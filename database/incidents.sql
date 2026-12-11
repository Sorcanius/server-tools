-- Only positively measured normal conditions may close a fault.
-- A missing object, partial/unavailable measurement, or an empty fallback array
-- is not evidence that an earlier fault has cleared.
CREATE OR REPLACE FUNCTION server_tools_eval.normal_local_observation(
    svc text, metric text, target text, body jsonb)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
    item jsonb;
    raw jsonb;
    n numeric;
    m numeric;
BEGIN
    IF body->>'collection_status' NOT IN ('ok','partial') OR body->>'collection_status' IS NULL
       OR jsonb_typeof(server_tools_eval.json_value(body->'violations')) IS DISTINCT FROM 'array' THEN
        RETURN false;
    END IF;
    IF svc='monitoring-cpu' AND target='' THEN
        CASE metric
            WHEN 'cpu_usage_percent' THEN n := server_tools_eval.number(body->>'cpu_usage_pct');
            WHEN 'cpu_iowait_percent' THEN n := server_tools_eval.number(body->>'cpu_iowait_pct');
            WHEN 'cpu_steal_percent' THEN n := server_tools_eval.number(body->>'cpu_steal_pct');
            WHEN 'cpu_load_normalized_5m' THEN
                RETURN coalesce(server_tools_eval.number(body->>'load_5m') >= 0
                    AND server_tools_eval.number(body->>'cpu_capacity_cores') > 0,false);
            ELSE RETURN false;
        END CASE;
        RETURN coalesce(n BETWEEN 0 AND 100,false);
    ELSIF svc='monitoring-memory' AND target='' THEN
        IF metric='ram_used_percent' THEN
            n := server_tools_eval.number(body->>'ram_used_bytes');
            m := server_tools_eval.number(body->>'ram_total_bytes');
        ELSIF metric='swap_used_percent' THEN
            n := server_tools_eval.number(body->>'swap_used_bytes');
            m := server_tools_eval.number(body->>'swap_total_bytes');
        ELSE RETURN false;
        END IF;
        RETURN coalesce(n>=0 AND m>0,false);
    ELSIF svc='monitoring-system' THEN
        IF metric='reboot_required' AND target='' THEN
            RETURN coalesce(body->>'reboot_required' IN ('false','0'),false);
        ELSIF metric='failed_units' THEN
            IF target='' THEN RETURN coalesce(server_tools_eval.uint(body->>'failed_units')=0,false); END IF;
            raw := server_tools_eval.json_value(body->'failed_unit_names');
            IF jsonb_typeof(raw) IS DISTINCT FROM 'array' THEN RETURN false; END IF;
            RETURN coalesce(NOT EXISTS (SELECT 1 FROM jsonb_array_elements(raw) x WHERE jsonb_typeof(x)<>'string')
                   AND NOT (raw ? target),false);
        END IF;
    ELSIF svc='monitoring-services' AND metric='service_state' THEN
        FOR item IN SELECT value FROM jsonb_array_elements(server_tools_eval.as_array(body->'services')) LOOP
            IF item->>'name'=target AND item->>'status'='ok' AND item->>'load'='loaded' THEN
                RETURN coalesce((item->>'expected'='active' AND item->>'active'='active'
                        AND item->>'sub' IN ('running','exited'))
                     OR (item->>'expected'='inactive' AND item->>'active'='inactive'),false);
            END IF;
        END LOOP;
    ELSIF svc='monitoring-filesystem' THEN
        FOR item IN SELECT value FROM jsonb_array_elements(server_tools_eval.as_array(body->'filesystems')) LOOP
            IF item->>'mountpoint'=target AND item->>'status'='ok' THEN
                IF metric='filesystem_used_percent' THEN
                    n := server_tools_eval.number(item->>'used_bytes');
                    m := server_tools_eval.number(item->>'available_bytes');
                    RETURN coalesce(n>=0 AND m>=0 AND n+m>0,false);
                ELSIF metric='inode_used_percent' THEN
                    RETURN coalesce(server_tools_eval.number(item->>'inodes_used')>=0
                        AND server_tools_eval.number(item->>'inodes_total')>0,false);
                END IF;
            END IF;
        END LOOP;
    ELSIF svc='monitoring-raid' AND metric='raid_state' THEN
        FOR item IN SELECT value FROM jsonb_array_elements(server_tools_eval.as_array(body->'arrays')) LOOP
            IF item->>'name'=target THEN
                RETURN coalesce(server_tools_eval.uint(item->>'degraded')=0
                       AND item->>'array_state' NOT IN ('inactive','clear','suspended'),false);
            END IF;
        END LOOP;
    ELSIF svc='monitoring-smart' THEN
        FOR item IN SELECT value FROM jsonb_array_elements(server_tools_eval.as_array(body->'disks')) LOOP
            IF item->>'device'=target AND item->>'status'='ok' AND item->>'passed'='true' THEN
                IF metric='smart_health' THEN
                    RETURN coalesce(server_tools_eval.uint(item->>'nvme_critical_warning'),0)=0;
                ELSIF metric='smart_sectors' THEN
                    RETURN coalesce(server_tools_eval.number(item->>'pending')=0
                           AND server_tools_eval.number(item->>'uncorrectable')=0,false);
                END IF;
            END IF;
        END LOOP;
    END IF;
    RETURN false;
END;
$$;

CREATE OR REPLACE VIEW server_tools_eval.v_local_samples AS
SELECT DISTINCT ON (device_id,service,event_id)
       device_id,service,event_id,event_time,body
FROM server_tools_eval.v_valid_events
WHERE service IN ('monitoring-cpu','monitoring-memory','monitoring-system',
                  'monitoring-services','monitoring-filesystem','monitoring-raid','monitoring-smart')
  AND body->>'exit_code'='0' AND body->>'collection_status' IN ('ok','partial')
  AND jsonb_typeof(server_tools_eval.json_value(body->'violations'))='array'
ORDER BY device_id,service,event_id,event_time DESC,body::text DESC;

CREATE OR REPLACE VIEW server_tools_eval.v_local_fault_reports AS
SELECT e.device_id,e.service,e.event_id,e.event_time,
       item->>'metric' AS metric,coalesce(item->>'target','') AS target,
       max(CASE item->>'severity' WHEN 'warning' THEN 1 WHEN 'error' THEN 2 WHEN 'critical' THEN 3 END) AS severity_rank
FROM server_tools_eval.v_local_samples e
CROSS JOIN LATERAL jsonb_array_elements(server_tools_eval.as_array(e.body->'violations')) item
WHERE item->>'severity' IN ('warning','error','critical') AND nullif(item->>'metric','') IS NOT NULL
GROUP BY e.device_id,e.service,e.event_id,e.event_time,item->>'metric',coalesce(item->>'target','');

CREATE OR REPLACE VIEW server_tools_eval.v_local_fault_points AS
WITH keys AS (
    SELECT device_id,service,metric,target,min(event_time) AS first_fault
    FROM server_tools_eval.v_local_fault_reports GROUP BY device_id,service,metric,target
)
SELECT k.device_id,k.service,k.metric,k.target,e.event_id,e.event_time,
       coalesce(r.severity_rank,0) AS severity_rank
FROM keys k
JOIN server_tools_eval.v_local_samples e ON e.device_id=k.device_id AND e.service=k.service
                                        AND e.event_time>=k.first_fault
LEFT JOIN server_tools_eval.v_local_fault_reports r ON r.device_id=k.device_id AND r.service=k.service
        AND r.metric=k.metric AND r.target=k.target AND r.event_id=e.event_id
WHERE r.severity_rank IS NOT NULL
   OR server_tools_eval.normal_local_observation(k.service,k.metric,k.target,e.body);

-- One row per continuous observed fault; no tolerated recovery gap.
CREATE OR REPLACE VIEW server_tools_eval.v_fault_history AS
WITH points AS (
    SELECT *,
       count(*) FILTER (WHERE severity_rank=0) OVER (
           PARTITION BY device_id,service,metric,target ORDER BY event_time,event_id
           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS episode,
       min(event_time) FILTER (WHERE severity_rank=0) OVER (
           PARTITION BY device_id,service,metric,target ORDER BY event_time,event_id
           ROWS BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING) AS next_normal
    FROM (
        SELECT device_id,service,metric,target,event_id,event_time,severity_rank FROM server_tools_eval.v_local_fault_points
        UNION ALL
        SELECT device_id,service,metric,target,event_id,event_time,severity_rank FROM server_tools_eval.v_cpu_rolling_fault_points
    ) observations
), episodes AS (
    SELECT device_id,service,metric,target,episode,min(event_time) AS started_at,
           max(event_time) AS last_fault_at,min(next_normal) AS ended_at,
           max(severity_rank) AS peak_severity_rank,
           min(event_time) FILTER (WHERE severity_rank>=2) AS first_error_at,
           (array_agg(severity_rank ORDER BY event_time DESC,event_id DESC))[1] AS last_severity_rank
    FROM points WHERE severity_rank>0
    GROUP BY device_id,service,metric,target,episode
)
SELECT device_id,service,metric,target,started_at,last_fault_at,ended_at,
       extract(epoch FROM coalesce(ended_at,CURRENT_TIMESTAMP)-started_at)::bigint AS duration_s,
       peak_severity_rank,first_error_at,last_severity_rank,
       CASE peak_severity_rank WHEN 1 THEN 'warning' WHEN 2 THEN 'error' WHEN 3 THEN 'critical' END AS peak_severity
FROM episodes;

CREATE OR REPLACE VIEW server_tools_eval.v_current_faults AS
WITH reported AS (
    SELECT h.device_id,h.service,h.metric,h.target,h.started_at,h.last_fault_at,
           h.last_severity_rank AS severity_rank,'observed'::text AS evidence
    FROM server_tools_eval.v_fault_history h
    LEFT JOIN server_tools_eval.v_latest_config c USING(device_id)
    WHERE h.ended_at IS NULL
      AND (c.device_id IS NULL OR h.service<>'monitoring-services' OR EXISTS (
          SELECT 1 FROM jsonb_array_elements(c.services) item WHERE item->>'name'=h.target))
      -- System-wide failed-unit findings must not duplicate explicitly monitored services.
      AND NOT (h.service='monitoring-system' AND h.metric='failed_units' AND EXISTS (
          SELECT 1 FROM jsonb_array_elements(server_tools_eval.as_array(c.services)) item WHERE item->>'name'=h.target))
), inferred AS (
    SELECT device_id,'monitoring-services'::text AS service,'service_state'::text AS metric,
           service_name AS target,offline_since AS started_at,NULL::timestamptz AS last_fault_at,
           3 AS severity_rank,'unreachable'::text AS evidence
    FROM server_tools_eval.v_monitored_services
    WHERE reachability='offline' AND expected='active'
    UNION ALL
    SELECT device_id,'job-run','runtime_exceeded',job_id,soft_limit_since,NULL::timestamptz,
           1,'completion_not_received'
    FROM server_tools_eval.v_job_overview WHERE soft_limit_since IS NOT NULL
    UNION ALL
    SELECT device_id,'job-run','missing_report',job_id,warning_at,NULL::timestamptz,
           CASE report_status WHEN 'error' THEN 2 ELSE 1 END,'report_not_received'
    FROM server_tools_eval.v_job_missing_status WHERE report_status IN ('warning','error')
    UNION ALL
    SELECT device_id,'job-run','technical_failure',job_id,started_at,last_fault_at,
           2,'observed'
    FROM server_tools_eval.v_job_technical_faults
    UNION ALL
    SELECT device_id,'job-run','missing_completion',job_id,deadline,NULL::timestamptz,
           2,'completion_not_received'
    FROM server_tools_eval.v_job_completion_missing
), merged AS (
    SELECT device_id,service,metric,target,min(started_at) AS started_at,max(last_fault_at) AS last_fault_at,
           max(severity_rank) AS severity_rank,
           CASE WHEN bool_or(evidence='unreachable') THEN 'unreachable'
                WHEN bool_or(evidence='completion_not_received') THEN 'completion_not_received'
                WHEN bool_or(evidence='report_not_received') THEN 'report_not_received'
                ELSE 'observed' END AS evidence
    FROM (SELECT * FROM reported UNION ALL SELECT * FROM inferred) q
    GROUP BY device_id,service,metric,target
)
SELECT m.*,coalesce(d.fqdn,m.device_id) AS fqdn,d.reachability,
       extract(epoch FROM CURRENT_TIMESTAMP-m.started_at)::bigint AS duration_s,
       CASE m.severity_rank WHEN 1 THEN 'warning' WHEN 2 THEN 'error' WHEN 3 THEN 'critical' END AS severity
FROM merged m LEFT JOIN server_tools_eval.v_device_reachability d USING(device_id);

CREATE OR REPLACE VIEW server_tools_eval.v_current_device_faults AS
SELECT device_id,fqdn,max(severity_rank) AS severity_rank,
       CASE max(severity_rank) WHEN 1 THEN 'warning' WHEN 2 THEN 'error' WHEN 3 THEN 'critical' END AS severity,
       count(*) AS fault_count,min(started_at) AS first_fault_at
FROM server_tools_eval.v_current_faults GROUP BY device_id,fqdn;

CREATE OR REPLACE VIEW server_tools_eval.v_fault_frequency AS
SELECT device_id,service,metric,target,
       count(*) FILTER (WHERE first_error_at > CURRENT_TIMESTAMP-interval '24 hours') AS errors_24h,
       count(*) FILTER (WHERE first_error_at > CURRENT_TIMESTAMP-interval '7 days') AS errors_7d
FROM server_tools_eval.v_fault_history
GROUP BY device_id,service,metric,target;
