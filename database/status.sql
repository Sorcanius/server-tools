CREATE OR REPLACE VIEW server_tools_eval.v_device_reachability AS
WITH heartbeat AS (
    SELECT DISTINCT ON (device_id) device_id, event_time AS last_seen, body,
           server_tools_eval.uint(body->>'interval_s') AS reported_interval_s
    FROM server_tools_eval.v_valid_events
    WHERE service = 'heartbeat' AND body->>'exit_code' = '0'
      AND body->>'category' = 'heartbeat'
    ORDER BY device_id, event_time DESC, event_id DESC, body::text DESC
), identities AS (
    SELECT device_id FROM heartbeat UNION SELECT device_id FROM server_tools_eval.v_latest_config
), effective AS (
    SELECT i.device_id, h.last_seen, c.config_time,
           coalesce(h.body->>'fqdn', c.device_id, i.device_id) AS fqdn,
           h.body->>'hostname' AS hostname, h.body->>'git_branch' AS git_branch,
           CASE WHEN c.device_id IS NOT NULL THEN j.interval_s ELSE h.reported_interval_s END AS interval_s,
           CASE WHEN c.device_id IS NOT NULL THEN coalesce(j.enabled,false) ELSE true END AS heartbeat_enabled,
           coalesce(j.max_delay_s,0) AS max_delay_s,
           coalesce(j.expected_duration_s,0) AS expected_duration_s
    FROM identities i
    LEFT JOIN heartbeat h USING (device_id)
    LEFT JOIN server_tools_eval.v_latest_config c USING (device_id)
    LEFT JOIN server_tools_eval.v_expected_jobs j ON j.device_id = i.device_id AND j.job_id = 'heartbeat'
), deadlines AS (
    SELECT *,
        CASE WHEN heartbeat_enabled AND interval_s BETWEEN 1 AND 86400 AND last_seen IS NOT NULL
             THEN last_seen + make_interval(secs => 2.2 * interval_s + max_delay_s + expected_duration_s)
        END AS offline_deadline
    FROM effective
)
SELECT *, CASE WHEN offline_deadline IS NULL THEN 'unknown'
               WHEN CURRENT_TIMESTAMP > offline_deadline THEN 'offline' ELSE 'online' END AS reachability,
       CASE WHEN CURRENT_TIMESTAMP > offline_deadline THEN offline_deadline END AS offline_since,
       coalesce(CURRENT_TIMESTAMP > offline_deadline + interval '30 days', false) AS long_term_offline
FROM deadlines;

CREATE OR REPLACE VIEW server_tools_eval.v_job_runs AS
WITH events AS (
    SELECT device_id, event_time, event_id, body,
           body->>'job_id' AS job_id, body->>'run_id' AS run_id,
           body->>'run_status' AS run_status,
           server_tools_eval.utc_time(body->>'scheduled_at') AS scheduled_at,
           server_tools_eval.utc_time(body->>'started_at') AS started_at,
           server_tools_eval.utc_time(body->>'finished_at') AS finished_at,
           server_tools_eval.uint(body->>'expected_duration_s') AS expected_duration_s
    FROM server_tools_eval.v_valid_events
    WHERE service = 'job-run'
      AND server_tools_eval.is_uuid(body->>'run_id')
      AND body->>'job_id' ~ '^[A-Za-z0-9][A-Za-z0-9._-]*$'
      AND body->>'run_status' IN ('running','success','failed','timeout','skipped')
), valid AS (
    SELECT * FROM events
    WHERE scheduled_at IS NOT NULL
      AND ((run_status = 'running' AND started_at IS NOT NULL AND finished_at IS NULL)
        OR (run_status = 'skipped' AND started_at IS NULL AND finished_at IS NOT NULL)
        OR (run_status IN ('success','failed','timeout') AND started_at IS NOT NULL AND finished_at >= started_at))
)
SELECT DISTINCT ON (device_id,job_id,run_id)
       device_id,job_id,run_id,run_status,scheduled_at,started_at,finished_at,event_time,event_id,
       server_tools_eval.uint(body->>'duration_s') AS duration_s,
       server_tools_eval.uint(body->>'timeout_s') AS timeout_s, expected_duration_s,
       server_tools_eval.uint(body->>'exit_code') AS exit_code, body->>'reason' AS reason
FROM valid
-- A late running message must never replace a terminal report of that run.
ORDER BY device_id,job_id,run_id,(run_status <> 'running') DESC,event_time DESC,event_id DESC,body::text DESC;

CREATE OR REPLACE VIEW server_tools_eval.v_job_overview AS
SELECT j.*, d.fqdn, d.reachability,
       f.event_time AS last_result_at, f.body->>'category' AS last_result_category,
       r.run_id, r.run_status AS reported_run_status, r.scheduled_at, r.started_at, r.finished_at,
       r.duration_s, r.exit_code,
       CASE WHEN NOT j.enabled THEN 'disabled'
            WHEN d.reachability IS DISTINCT FROM 'online' THEN 'unconfirmed'
            WHEN r.run_status = 'running' THEN 'running_reported'
            WHEN r.run_status IS NOT NULL THEN r.run_status
            WHEN f.event_time IS NOT NULL THEN 'result_reported'
            ELSE 'unknown' END AS observation_status,
       CASE WHEN j.enabled AND d.reachability = 'online' AND r.run_status = 'running'
                 AND r.expected_duration_s > 0
                 AND CURRENT_TIMESTAMP > r.started_at + make_interval(secs=>r.expected_duration_s)
            THEN r.started_at + make_interval(secs=>r.expected_duration_s) END AS soft_limit_since
FROM server_tools_eval.v_expected_jobs j
LEFT JOIN server_tools_eval.v_device_reachability d USING (device_id)
LEFT JOIN LATERAL (
    SELECT event_time,body FROM server_tools_eval.v_valid_events e
    WHERE e.device_id=j.device_id AND e.service=j.service_name
      AND (e.body->>'job_id' IS NULL OR e.body->>'job_id'=j.job_id)
    ORDER BY e.event_time DESC,e.event_id DESC,e.body::text DESC LIMIT 1
) f ON true
LEFT JOIN LATERAL (
    SELECT * FROM server_tools_eval.v_job_runs r
    WHERE r.device_id=j.device_id AND r.job_id=j.job_id
    ORDER BY scheduled_at DESC,event_time DESC,event_id DESC LIMIT 1
) r ON true;

CREATE OR REPLACE VIEW server_tools_eval.v_monitored_services AS
WITH wanted AS (
    SELECT c.device_id, c.config_time, s->>'name' AS service_name,s->>'expected' AS expected
    FROM server_tools_eval.v_latest_config c
    CROSS JOIN LATERAL jsonb_array_elements(c.services) s
), observed AS (
    SELECT w.*, d.fqdn,d.reachability,d.offline_since,
           e.event_time AS observation_time,
           o.item->>'active' AS last_observed_state,
           o.item->>'sub' AS last_observed_substate,
           o.item->>'status' AS row_status,
           o.item->>'expected' AS reported_expected,
           o.item->>'load' AS load_state,
           CASE WHEN j.interval_s IS NOT NULL THEN
               e.event_time + make_interval(secs=>2.2*j.interval_s+coalesce(j.max_delay_s,0)+coalesce(j.expected_duration_s,0))
           END AS fresh_until
    FROM wanted w
    JOIN server_tools_eval.v_device_reachability d USING (device_id)
    LEFT JOIN server_tools_eval.v_expected_jobs j ON j.device_id=w.device_id AND j.job_id='monitoring-services'
    LEFT JOIN LATERAL (
        SELECT event_time,body FROM server_tools_eval.v_valid_events e
        WHERE e.device_id=w.device_id AND e.service='monitoring-services'
        ORDER BY event_time DESC,event_id DESC,body::text DESC LIMIT 1
    ) e ON true
    LEFT JOIN LATERAL (
        SELECT item FROM jsonb_array_elements(server_tools_eval.as_array(e.body->'services')) item
        WHERE item->>'name'=w.service_name AND e.body->>'exit_code'='0'
          AND e.body->>'collection_status' IN ('ok','partial')
        LIMIT 1
    ) o ON true
), state AS (
    SELECT *,
           CASE WHEN reachability='offline' THEN 'unreachable'
                WHEN reachability IS DISTINCT FROM 'online' OR observation_time IS NULL
                  OR fresh_until IS NULL OR CURRENT_TIMESTAMP > fresh_until
                  OR row_status IS DISTINCT FROM 'ok' OR reported_expected IS DISTINCT FROM expected
                THEN 'unknown'
                ELSE coalesce(last_observed_state,'unknown') END AS observed_state
    FROM observed
)
SELECT *,
       CASE WHEN observed_state='unreachable' AND expected='active' THEN 'critical'
            WHEN observed_state IN ('unknown','unreachable','activating','deactivating','reloading') THEN NULL
            WHEN load_state IS DISTINCT FROM 'loaded' OR observed_state='failed' THEN 'error'
            WHEN expected='active' AND observed_state='inactive' THEN 'error'
            WHEN expected='inactive' AND observed_state='active' THEN 'warning'
            WHEN expected='inactive' AND observed_state='failed' THEN 'error'
       END AS severity
FROM state;
