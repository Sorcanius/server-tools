-- Central counter analysis; no sender changes or new stored measurements.
CREATE OR REPLACE FUNCTION server_tools_eval.cpu_tick_delta(previous jsonb, current_ticks jsonb)
RETURNS numeric[] LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
    k text;
    a numeric;
    b numeric;
    total numeric := 0;
    busy numeric := 0;
BEGIN
    IF jsonb_typeof(previous) IS DISTINCT FROM 'object'
       OR jsonb_typeof(current_ticks) IS DISTINCT FROM 'object' THEN
        RETURN NULL;
    END IF;
    FOREACH k IN ARRAY ARRAY['user','nice','system','idle','iowait','irq','softirq','steal'] LOOP
        a := server_tools_eval.number(previous->>k);
        b := server_tools_eval.number(current_ticks->>k);
        IF a IS NULL OR b IS NULL OR a<0 OR b<a OR trunc(a)<>a OR trunc(b)<>b THEN
            RETURN NULL;
        END IF;
        total := total+b-a;
        IF k NOT IN ('idle','iowait','steal') THEN busy := busy+b-a; END IF;
    END LOOP;
    IF total<=0 THEN RETURN NULL; END IF;
    RETURN ARRAY[busy,total];
END;
$$;

-- Deduplicate retransmissions, then conservatively reject contradictory
-- counter samples at an identical timestamp by treating that point as invalid.
CREATE OR REPLACE VIEW server_tools_eval.v_counter_samples AS
WITH dedup AS (
    SELECT DISTINCT ON (device_id,service,event_id)
           device_id,service,event_id,event_time,body
    FROM server_tools_eval.v_valid_events
    WHERE service IN ('monitoring-cpu','monitoring-memory')
    ORDER BY device_id,service,event_id,event_time DESC,body::text DESC
), fields AS (
    SELECT device_id,service,event_id,event_time,
           body->>'scope' AS scope,body->>'boot_id' AS boot_id,
           body->>'exit_code'='0' AND body->>'collection_status'='ok' AS valid,
           server_tools_eval.uint(body->>'interval_s') AS interval_s,
           server_tools_eval.number(body->>'cpu_capacity_cores') AS capacity,
           server_tools_eval.number(body->>'cpu_usage_usec') AS cpu_usec,
           server_tools_eval.json_value(body->'cpu_ticks') AS ticks,
           server_tools_eval.number(body->>'oom_kill_count') AS oom_count
    FROM dedup
), ranked AS (
    SELECT *,count(*) OVER (PARTITION BY device_id,service,event_time) AS simultaneous,
           row_number() OVER (PARTITION BY device_id,service,event_time ORDER BY event_id DESC) AS position
    FROM fields
)
SELECT device_id,service,event_id,event_time,scope,boot_id,
       coalesce(valid,false) AND simultaneous=1 AS valid,
       interval_s,capacity,cpu_usec,ticks,oom_count
FROM ranked WHERE position=1;

CREATE OR REPLACE VIEW server_tools_eval.v_counter_pairs AS
SELECT *,
       lag(event_time) OVER w AS previous_time,
       lag(valid) OVER w AS previous_valid,
       lag(scope) OVER w AS previous_scope,
       lag(boot_id) OVER w AS previous_boot_id,
       lag(interval_s) OVER w AS previous_interval_s,
       lag(capacity) OVER w AS previous_capacity,
       lag(cpu_usec) OVER w AS previous_usec,
       lag(ticks) OVER w AS previous_ticks,
       lag(oom_count) OVER w AS previous_oom_count
FROM server_tools_eval.v_counter_samples
WINDOW w AS (PARTITION BY device_id,service ORDER BY event_time);

CREATE OR REPLACE VIEW server_tools_eval.v_cpu_counter_intervals AS
WITH compatible AS (
    SELECT *,
           extract(epoch FROM event_time-previous_time) AS seconds,
           CASE WHEN scope='system'
                THEN server_tools_eval.cpu_tick_delta(previous_ticks,ticks) END AS tick_delta
    FROM server_tools_eval.v_counter_pairs
    WHERE service='monitoring-cpu' AND valid AND previous_valid
      AND scope IN ('system','cgroup-v2-visible-root') AND scope=previous_scope
      AND nullif(boot_id,'') IS NOT NULL AND boot_id=previous_boot_id
      AND capacity>0 AND capacity=previous_capacity
      AND interval_s>0 AND interval_s=previous_interval_s
      AND event_time>previous_time
), usable AS (
    SELECT *,
           CASE WHEN scope='system' THEN tick_delta[1]/nullif(tick_delta[2],0)
                WHEN previous_usec>=0 AND cpu_usec>=previous_usec
                     AND trunc(previous_usec)=previous_usec AND trunc(cpu_usec)=cpu_usec
                THEN (cpu_usec-previous_usec)/(seconds*1000000*capacity) END AS usage_fraction
    FROM compatible
    -- A gap greater than 1.5 times the nominal cadence is not full coverage.
    WHERE seconds<=1.5*interval_s
)
SELECT device_id,event_id,previous_time AS start_time,event_time AS end_time,
       scope,boot_id,capacity,interval_s,seconds,100*usage_fraction AS usage_pct
FROM usable
-- A cgroup's short-term quota/measurement can produce >100%; reject rather
-- than silently clamp or manufacture a normal value.
WHERE usage_fraction BETWEEN 0 AND 1;

-- Window estimates end at the actual sample timestamp, not query time.
-- Only uninterrupted full coverage with the same scope, boot and capacity
-- is usable. At window edges assume constant mean utilization within the
-- overlapping counter interval; exact intra-interval variation is unknown.
CREATE OR REPLACE VIEW server_tools_eval.v_cpu_rolling AS
WITH ends AS (
    SELECT device_id,event_id,event_time,scope,boot_id,capacity,interval_s,valid
    FROM server_tools_eval.v_counter_samples WHERE service='monitoring-cpu'
), weighted AS (
    SELECT e.device_id,e.event_id,e.event_time,w.window_s,
           coalesce(sum(x.overlap_s),0) AS covered_s,
           CASE WHEN e.valid AND e.interval_s<=w.window_s
                     AND sum(x.overlap_s)=w.window_s
                THEN sum(x.overlap_s*i.capacity*i.usage_pct)/
                     nullif(sum(x.overlap_s*i.capacity),0) END AS usage_pct
    FROM ends e CROSS JOIN (VALUES (60),(300),(900)) w(window_s)
    LEFT JOIN server_tools_eval.v_cpu_counter_intervals i
      ON i.device_id=e.device_id AND i.scope=e.scope AND i.boot_id=e.boot_id
     AND i.capacity=e.capacity AND i.interval_s=e.interval_s
     AND i.end_time>e.event_time-make_interval(secs=>w.window_s)
     AND i.start_time<e.event_time AND i.end_time<=e.event_time
    LEFT JOIN LATERAL (
        SELECT extract(epoch FROM least(i.end_time,e.event_time)-
            greatest(i.start_time,e.event_time-make_interval(secs=>w.window_s))) AS overlap_s
        WHERE i.end_time IS NOT NULL
    ) x ON true
    GROUP BY e.device_id,e.event_id,e.event_time,w.window_s,e.valid,e.interval_s
)
SELECT *,
       CASE WHEN usage_pct IS NULL THEN NULL
            WHEN window_s=900 AND usage_pct>=90 THEN 3
            WHEN window_s=900 AND usage_pct>=85 THEN 2
            WHEN window_s=300 AND usage_pct>=97 THEN 2
            WHEN window_s=900 AND usage_pct>=80 THEN 1
            WHEN window_s=300 AND usage_pct>=90 THEN 1
            WHEN window_s=60 AND usage_pct>=95 THEN 1
            ELSE 0 END AS severity_rank
FROM weighted;

-- Each horizon retains its last valid assessment when the next window lacks
-- coverage. Merge the three horizons into one sustained-CPU fault type.
CREATE OR REPLACE VIEW server_tools_eval.v_cpu_rolling_fault_points AS
WITH groups AS (
    SELECT *,
           count(severity_rank) OVER (
             PARTITION BY device_id,window_s ORDER BY event_time,event_id
             ROWS UNBOUNDED PRECEDING) AS valid_group
    FROM server_tools_eval.v_cpu_rolling
), retained AS (
    SELECT *,max(severity_rank) OVER (PARTITION BY device_id,window_s,valid_group) AS retained_rank
    FROM groups
)
SELECT device_id,'monitoring-cpu'::text AS service,'cpu_usage_rolling'::text AS metric,
       ''::text AS target,event_id,event_time,max(retained_rank) AS severity_rank
FROM retained
GROUP BY device_id,event_id,event_time
HAVING count(severity_rank)>0 AND max(retained_rank) IS NOT NULL;

-- OOM kills are observed counter increments, not an active fault.
-- A first sample, counter reset, scope/boot change or intervening invalid
-- sample creates a new baseline. A long valid-to-valid interval can contain
-- kills but cannot identify their actual timestamps.
CREATE OR REPLACE VIEW server_tools_eval.v_oom_events AS
SELECT device_id,event_id,scope,boot_id,previous_time AS interval_start,
       event_time AS observed_at,oom_count-previous_oom_count AS kill_count,
       CASE WHEN interval_s>0 AND interval_s=previous_interval_s
            THEN event_time-previous_time>make_interval(secs=>1.5*interval_s)
            ELSE NULL END AS detection_gap
FROM server_tools_eval.v_counter_pairs
WHERE service='monitoring-memory' AND valid AND previous_valid
  AND scope IN ('system','cgroup-v2-visible-root') AND scope=previous_scope
  AND nullif(boot_id,'') IS NOT NULL AND boot_id=previous_boot_id
  AND previous_oom_count>=0 AND oom_count>previous_oom_count
  AND trunc(previous_oom_count)=previous_oom_count AND trunc(oom_count)=oom_count
  AND event_time>previous_time;

CREATE OR REPLACE VIEW server_tools_eval.v_oom_frequency AS
SELECT device_id,
       count(*) FILTER (WHERE observed_at>CURRENT_TIMESTAMP-interval '24 hours') AS observations_24h,
       count(*) FILTER (WHERE observed_at>CURRENT_TIMESTAMP-interval '7 days') AS observations_7d,
       coalesce(sum(kill_count) FILTER (WHERE observed_at>CURRENT_TIMESTAMP-interval '24 hours'),0) AS kills_24h,
       coalesce(sum(kill_count) FILTER (WHERE observed_at>CURRENT_TIMESTAMP-interval '7 days'),0) AS kills_7d
FROM server_tools_eval.v_oom_events GROUP BY device_id;
