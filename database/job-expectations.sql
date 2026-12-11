-- Receiver-side cron expectations. No device action or source DDL.
CREATE OR REPLACE FUNCTION server_tools_eval.cron_values(spec text, minimum integer, maximum integer)
RETURNS integer[] LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE
    atom text;
    bits text[];
    bounds text[];
    lo integer;
    hi integer;
    stride integer;
    result integer[] := '{}';
BEGIN
    FOREACH atom IN ARRAY string_to_array(spec,',') LOOP
        IF atom !~ '^([*]|[0-9]{1,2}(-[0-9]{1,2})?)(/[1-9][0-9]{0,2})?$' THEN RETURN NULL; END IF;
        bits := string_to_array(atom,'/');
        stride := coalesce(bits[2]::integer,1);
        IF bits[1]='*' THEN lo:=minimum; hi:=maximum;
        ELSE
            bounds := string_to_array(bits[1],'-');
            lo:=bounds[1]::integer; hi:=coalesce(bounds[2]::integer,lo);
        END IF;
        IF lo<minimum OR hi>maximum OR lo>hi THEN RETURN NULL; END IF;
        result := result || ARRAY(SELECT generate_series(lo,hi,stride));
    END LOOP;
    RETURN ARRAY(SELECT DISTINCT x FROM unnest(result) x ORDER BY x);
END;
$$;

-- Return the first n nominal UTC slots strictly after the anchor.
-- Match the scheduler's numeric cron, DOM/DOW OR and Sunday 0/7.
-- Test both offsets around a local day and round-trip the wall-clock time:
-- nonexistent DST slots are omitted; repeated wall-clock slots are included.
-- Search is bounded (eight calendar years); an unresolvable schedule remains
-- unknown rather than inventing an interval.
CREATE OR REPLACE FUNCTION server_tools_eval.next_cron_slots(
    schedule text, zone_name text, after_time timestamptz, wanted integer)
RETURNS SETOF timestamptz LANGUAGE plpgsql STABLE STRICT AS $$
DECLARE
    fields text[];
    mins integer[];
    hours integer[];
    doms integer[];
    months integer[];
    dows integer[];
    day_value date;
    end_day date;
    local_dow integer;
    slot timestamptz;
    emitted integer := 0;
BEGIN
    IF wanted NOT BETWEEN 1 AND 6 OR NOT isfinite(after_time)
       OR length(schedule)>256
       OR NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name=zone_name) THEN RETURN; END IF;
    fields:=regexp_split_to_array(btrim(schedule),'[[:space:]]+');
    IF cardinality(fields)<>5 THEN RETURN; END IF;
    mins:=server_tools_eval.cron_values(fields[1],0,59);
    hours:=server_tools_eval.cron_values(fields[2],0,23);
    doms:=server_tools_eval.cron_values(fields[3],1,31);
    months:=server_tools_eval.cron_values(fields[4],1,12);
    dows:=server_tools_eval.cron_values(fields[5],0,7);
    IF mins IS NULL OR hours IS NULL OR doms IS NULL OR months IS NULL OR dows IS NULL THEN RETURN; END IF;
    IF 7=ANY(dows) THEN dows:=array_append(dows,0); END IF;
    day_value:=(after_time AT TIME ZONE zone_name)::date;
    end_day:=(day_value+interval '8 years')::date;
    WHILE day_value<=end_day LOOP
        local_dow:=extract(dow FROM day_value)::integer;
        IF extract(month FROM day_value)::integer=ANY(months) AND
            ((fields[3]='*' AND local_dow=ANY(dows)) OR
             (fields[5]='*' AND extract(day FROM day_value)::integer=ANY(doms)) OR
             (fields[3]<>'*' AND fields[5]<>'*' AND
                 (extract(day FROM day_value)::integer=ANY(doms) OR local_dow=ANY(dows)))) THEN
            FOR slot IN
                WITH offsets AS (
                    SELECT DISTINCT (probe AT TIME ZONE zone_name)-(probe AT TIME ZONE 'UTC') AS utc_offset
                    FROM generate_series(
                        (day_value::timestamp AT TIME ZONE 'UTC')-interval '36 hours',
                        (day_value::timestamp AT TIME ZONE 'UTC')+interval '60 hours',
                        interval '6 hours') probe
                ), walls AS (
                    SELECT day_value::timestamp+make_interval(hours=>h,mins=>m) AS wall
                    FROM unnest(hours) h CROSS JOIN unnest(mins) m
                ), candidates AS (
                    SELECT DISTINCT wall,(wall-utc_offset) AT TIME ZONE 'UTC' AS candidate
                    FROM walls CROSS JOIN offsets
                )
                SELECT candidate FROM candidates
                WHERE candidate>after_time AND candidate AT TIME ZONE zone_name=wall
                ORDER BY candidate LIMIT wanted-emitted
            LOOP
                RETURN NEXT slot;
                emitted:=emitted+1;
                IF emitted>=wanted THEN RETURN; END IF;
            END LOOP;
        END IF;
        day_value:=day_value+1;
    END LOOP;
END;
$$;

-- Repeated hourly snapshots must not reset the monitoring clock. Only the
-- last contiguous run of the same effective job definition and time zone
-- is relevant. Missing/invalid snapshots never erase previous expectations.
CREATE OR REPLACE VIEW server_tools_eval.v_job_config_epochs AS
WITH configs AS MATERIALIZED (
    SELECT DISTINCT ON (device_id,event_id) device_id,event_time,event_id,
           body->>'cron_timezone' AS cron_timezone,
           server_tools_eval.json_value(body->'jobs') AS jobs
    FROM server_tools_eval.v_valid_events
    WHERE service='config-snapshot' AND server_tools_eval.valid_snapshot(body)
    ORDER BY device_id,event_id,event_time DESC,body::text DESC
), current_jobs AS (
    SELECT c.device_id,c.config_time,c.event_id,c.cron_timezone,j AS definition,j->>'job_id' AS job_id
    FROM server_tools_eval.v_latest_config c
    CROSS JOIN LATERAL jsonb_array_elements(c.jobs) j
), observations AS (
    SELECT j.device_id,j.job_id,j.definition,j.cron_timezone AS current_zone,
           c.event_time,c.event_id,
           c.cron_timezone=j.cron_timezone AND coalesce(o.definition=j.definition,false) AS same
    FROM current_jobs j JOIN configs c ON c.device_id=j.device_id
      AND (c.event_time,c.event_id)<=(j.config_time,j.event_id)
    LEFT JOIN LATERAL (
        SELECT item AS definition FROM jsonb_array_elements(c.jobs) item
        WHERE item->>'job_id'=j.job_id
    ) o ON true
), periods AS (
    SELECT *,count(*) FILTER (WHERE NOT same) OVER (
        PARTITION BY device_id,job_id ORDER BY event_time DESC,event_id DESC
        ROWS UNBOUNDED PRECEDING) AS later_changes
    FROM observations
)
SELECT device_id,job_id,min(event_time) AS effective_since
FROM periods WHERE same AND later_changes=0 GROUP BY device_id,job_id;

-- Reappearance after a known heartbeat gap begins a fresh expectation
-- period for missing reports, without deleting raw results/fault history.
-- The current heartbeat policy is used for past gap estimation.
CREATE OR REPLACE VIEW server_tools_eval.v_job_online_epochs AS
WITH beats AS (
    SELECT DISTINCT device_id,event_time
    FROM server_tools_eval.v_valid_events
    WHERE service='heartbeat' AND body->>'exit_code'='0' AND body->>'category'='heartbeat'
), gaps AS (
    SELECT *,lag(event_time) OVER (PARTITION BY device_id ORDER BY event_time) AS previous_time
    FROM beats
)
SELECT g.device_id,max(g.event_time) AS online_since
FROM gaps g JOIN server_tools_eval.v_device_reachability d USING(device_id)
WHERE d.heartbeat_enabled AND d.interval_s>0
  AND (previous_time IS NULL OR g.event_time-previous_time >
       make_interval(secs=>2.2*d.interval_s+d.max_delay_s+d.expected_duration_s))
GROUP BY g.device_id;

-- Evaluate the last positively reported execution, not packet arrival time.
-- For legacy reports without a nominal slot, use the event timestamp as a
-- conservative baseline. An enabled job without a report starts at its
-- first eligible nominal slot, not the timestamp of every periodic snapshot.
CREATE OR REPLACE VIEW server_tools_eval.v_job_missing_status AS
WITH context AS (
    SELECT j.*,c.effective_since,o.online_since,
           greatest(c.effective_since,o.online_since) AS eligible_since
    FROM server_tools_eval.v_job_overview j
    LEFT JOIN server_tools_eval.v_job_config_epochs c USING(device_id,job_id)
    LEFT JOIN server_tools_eval.v_job_online_epochs o USING(device_id)
), reports AS (
    SELECT j.*,r.event_time AS evidence_time,r.nominal AS evidence_slot,
           CASE WHEN j.run_telemetry THEN 0
                WHEN j.expected_duration_s IS NOT NULL THEN j.expected_duration_s
                WHEN j.timeout_s>0 THEN j.timeout_s+60
                ELSE NULL END AS runtime_allowance_s
    FROM context j
    LEFT JOIN LATERAL (
        SELECT evidence.event_time,evidence.nominal
        FROM (
            SELECT e.event_time,
                   CASE WHEN e.body->>'job_id'=j.job_id AND
                          server_tools_eval.utc_time(e.body->>'scheduled_at')<=e.event_time
                        THEN server_tools_eval.utc_time(e.body->>'scheduled_at') END AS nominal
            FROM server_tools_eval.v_valid_events e
            WHERE e.device_id=j.device_id AND e.service=j.service_name
              AND e.event_time>=j.eligible_since
              AND e.body->>'category' IS DISTINCT FROM 'debug'
              AND (e.body->>'job_id' IS NULL OR e.body->>'job_id'=j.job_id)
            UNION ALL
            SELECT run.event_time,run.scheduled_at
            FROM server_tools_eval.v_job_runs run
            WHERE run.device_id=j.device_id AND run.job_id=j.job_id
              AND run.event_time>=j.eligible_since AND run.scheduled_at<=run.event_time
        ) evidence
        WHERE evidence.nominal IS NULL OR evidence.nominal>=j.eligible_since
        ORDER BY coalesce(evidence.nominal,evidence.event_time) DESC,evidence.event_time DESC
        LIMIT 1
    ) r ON j.enabled AND j.reachability='online' AND j.eligible_since IS NOT NULL
), baseline AS (
    SELECT j.*,
           CASE WHEN NOT j.enabled OR j.job_id='heartbeat' OR j.reachability IS DISTINCT FROM 'online'
                       OR j.eligible_since IS NULL OR j.runtime_allowance_s IS NULL
                       OR j.max_delay_s IS NULL THEN NULL
                ELSE coalesce(j.evidence_slot,j.evidence_time,first_slot.slot) END AS baseline_at
    FROM reports j
    LEFT JOIN LATERAL (
        SELECT slot FROM server_tools_eval.next_cron_slots(j.schedule,j.cron_timezone,j.eligible_since,1) slot
    ) first_slot ON j.enabled AND j.reachability='online' AND j.job_id<>'heartbeat'
                        AND j.evidence_time IS NULL AND j.eligible_since IS NOT NULL
), upcoming AS (
    SELECT b.*,slots.points
    FROM baseline b
    LEFT JOIN LATERAL (
        SELECT array_agg(slot ORDER BY slot) AS points
        FROM server_tools_eval.next_cron_slots(b.schedule,b.cron_timezone,b.baseline_at,5) slot
    ) slots ON b.baseline_at IS NOT NULL
), deadlines AS (
    SELECT *,
        -- Count actual future slots, including variable calendar spacing.
        -- For regular plans this is 1.2/2.2/5*T from the nominal baseline.
        CASE WHEN cardinality(points)>=2 THEN
            points[1]+(points[2]-points[1])*0.2
             +make_interval(secs=>max_delay_s+runtime_allowance_s) END AS info_at,
        CASE WHEN cardinality(points)>=3 THEN
            points[2]+(points[3]-points[2])*0.2
             +make_interval(secs=>max_delay_s+runtime_allowance_s) END AS warning_at,
        CASE WHEN cardinality(points)>=5 THEN
            points[5]+make_interval(secs=>max_delay_s+runtime_allowance_s) END AS error_at
    FROM upcoming
)
SELECT device_id,job_id,service_name,fqdn,enabled,reachability,schedule,cron_timezone,
       effective_since,online_since,eligible_since,evidence_time,evidence_slot,baseline_at,
       runtime_allowance_s,info_at,warning_at,error_at,
       CASE WHEN NOT enabled THEN 'disabled'
            WHEN job_id='heartbeat' THEN 'reachability_only'
            WHEN reachability IS DISTINCT FROM 'online' THEN 'unconfirmed'
            WHEN baseline_at IS NULL OR info_at IS NULL THEN 'unknown'
            WHEN evidence_time IS NULL AND CURRENT_TIMESTAMP<=baseline_at THEN 'waiting_for_first_slot'
            WHEN CURRENT_TIMESTAMP>error_at THEN 'error'
            WHEN CURRENT_TIMESTAMP>warning_at THEN 'warning'
            WHEN CURRENT_TIMESTAMP>info_at THEN 'late'
            ELSE 'on_schedule' END AS report_status
FROM deadlines;

-- Reported technical failures are not equivalent to missing data. Retain
-- last actual failed/timeout terminal outcome until a successful terminal
-- result; a skip/running event alone is not recovery.
CREATE OR REPLACE VIEW server_tools_eval.v_job_technical_faults AS
WITH outcomes AS (
    SELECT r.*,lag(run_status) OVER w AS previous_status
    FROM server_tools_eval.v_job_runs r
    WHERE run_status IN ('success','failed','timeout')
    WINDOW w AS (PARTITION BY device_id,job_id ORDER BY scheduled_at,event_time,event_id)
), periods AS (
    SELECT *,count(*) FILTER (WHERE run_status='success') OVER (
      PARTITION BY device_id,job_id ORDER BY scheduled_at,event_time,event_id
      ROWS UNBOUNDED PRECEDING) AS episode
    FROM outcomes
), latest AS (
    SELECT DISTINCT ON (device_id,job_id) device_id,job_id,episode,run_status,event_time,finished_at
    FROM periods ORDER BY device_id,job_id,scheduled_at DESC,event_time DESC,event_id DESC
), faults AS (
    SELECT p.device_id,p.job_id,p.episode,min(p.finished_at) AS started_at,max(p.finished_at) AS last_fault_at
    FROM periods p WHERE p.run_status IN ('failed','timeout')
    GROUP BY p.device_id,p.job_id,p.episode
)
SELECT l.device_id,l.job_id,l.run_status,f.started_at,f.last_fault_at
FROM latest l JOIN faults f USING(device_id,job_id,episode)
JOIN server_tools_eval.v_expected_jobs j USING(device_id,job_id)
WHERE j.enabled AND l.run_status IN ('failed','timeout');

CREATE OR REPLACE VIEW server_tools_eval.v_job_completion_missing AS
SELECT j.device_id,j.job_id,j.run_id,
       j.started_at+make_interval(secs=>r.timeout_s+60) AS deadline
FROM server_tools_eval.v_job_overview j
JOIN server_tools_eval.v_job_runs r USING(device_id,job_id,run_id)
WHERE j.enabled AND j.reachability='online' AND r.run_status='running'
  AND r.timeout_s>0 AND CURRENT_TIMESTAMP>j.started_at+make_interval(secs=>r.timeout_s+60);
