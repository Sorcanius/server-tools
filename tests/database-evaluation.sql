\set ON_ERROR_STOP on
-- Disposable database only. All devices and measurements are synthetic.
CREATE SCHEMA eval_fixture;
CREATE TABLE eval_fixture.heartbeat (
    time timestamptz, device_id text, event_id text, db_version integer,
    fqdn text, hostname text, git_branch text, interval_s integer, exit_code integer, category text
);
CREATE TABLE eval_fixture."config-snapshot" (
    time timestamptz, device_id text, event_id text, db_version integer,
    snapshot_version integer,snapshot_status text,snapshot_hash text,cron_timezone text,git_commit text,
    snapshot_interval_s integer,snapshot_offset_s integer,groups text,jobs text,services text
);
CREATE TABLE eval_fixture."job-run" (
    time timestamptz,device_id text,event_id text,db_version integer,job_id text,run_id text,run_status text,
    scheduled_at text,started_at text,finished_at text,duration_s integer,timeout_s integer,
    expected_duration_s integer,exit_code integer,reason text
);
CREATE TABLE eval_fixture."monitoring-cpu" (
    time timestamptz,device_id text,event_id text,db_version integer,exit_code integer,
    category text,collection_status text,cpu_usage_pct double precision,violations text
);
CREATE TABLE eval_fixture."monitoring-services" (
    time timestamptz,device_id text,event_id text,db_version integer,exit_code integer,
    collection_status text,services text,violations text
);
\set source_schema eval_fixture
\set source_naming hyphen
\ir ../database/install.sql

BEGIN;
INSERT INTO eval_fixture.heartbeat VALUES
 (now()-interval '10 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','hb-a',3,'online.example','online','development',60,0,'heartbeat'),
 (now()-interval '31 days','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','hb-b',3,'offline.example','offline','development',60,0,'heartbeat'),
 (now()-interval '10 minutes','cccccccc-cccc-4ccc-8ccc-cccccccccccc','hb-c',3,'neutral.example','neutral','development',60,0,'heartbeat'),
 (now()+interval '1 hour','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','future',3,'offline.example','offline','development',60,0,'heartbeat');

CREATE FUNCTION eval_fixture.snapshot(device text, id text, at_time timestamptz, services text, status text DEFAULT 'complete')
RETURNS void LANGUAGE sql AS $$
INSERT INTO eval_fixture."config-snapshot" VALUES
 (at_time,device,id,3,1,status,repeat('a',64),'UTC',repeat('b',40),3600,0,
  '{"base":true,"monitoring":true}',
  '[{"job_id":"heartbeat","service_name":"heartbeat","group":"base","enabled":true,"job_enabled":true,"schedule":"* * * * *","interval_s":60,"max_delay_s":0,"delay_source":"legacy","offset_s":null,"timeout_s":60,"expected_duration_s":null,"run_telemetry":false},
    {"job_id":"monitoring-services","service_name":"monitoring-services","group":"monitoring","enabled":true,"job_enabled":true,"schedule":"* * * * *","interval_s":60,"max_delay_s":0,"delay_source":"legacy","offset_s":null,"timeout_s":15,"expected_duration_s":null,"run_telemetry":false},
    {"job_id":"debian-update","service_name":"debian-update","group":"base","enabled":true,"job_enabled":true,"schedule":"0 4 * * *","interval_s":86400,"max_delay_s":0,"delay_source":"legacy","offset_s":null,"timeout_s":0,"expected_duration_s":30,"run_telemetry":true},
    {"job_id":"monitoring-cpu","service_name":"monitoring-cpu","group":"monitoring","enabled":false,"job_enabled":false,"schedule":"* * * * *","interval_s":60,"max_delay_s":0,"delay_source":"legacy","offset_s":null,"timeout_s":15,"expected_duration_s":null,"run_telemetry":false}]',
  services)
$$;
SELECT eval_fixture.snapshot('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cfg-a',now()-interval '5 minutes',
 '[{"name":"example.service","expected":"active"}]');
SELECT eval_fixture.snapshot('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','cfg-b',now()-interval '32 days',
 '[{"name":"example.service","expected":"active"},{"name":"stopped.service","expected":"inactive"}]');
SELECT eval_fixture.snapshot('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','cfg-invalid',now()-interval '1 minute','[]','partial');
SELECT eval_fixture.snapshot('cccccccc-cccc-4ccc-8ccc-cccccccccccc','cfg-c',now()-interval '15 minutes','[]');

INSERT INTO eval_fixture."monitoring-services" VALUES
 (now()-interval '20 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','service-a',3,0,'ok',
 '[{"name":"example.service","expected":"active","active":"active","sub":"running","load":"loaded","status":"ok"}]','[]');
INSERT INTO eval_fixture."monitoring-cpu" VALUES
 (now()-interval '300 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cpu-1',3,0,'warning','ok',91,'[{"metric":"cpu_usage_percent","severity":"warning","value":91}]'),
 (now()-interval '240 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cpu-2',3,0,'error','ok',98,'[{"metric":"cpu_usage_percent","severity":"error","value":98}]'),
 (now()-interval '240 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cpu-2',3,0,'error','ok',98,'[{"metric":"cpu_usage_percent","severity":"error","value":98}]'),
 (now()-interval '180 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cpu-3',3,0,'unknown','partial',NULL,'[]'),
 (now()-interval '120 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cpu-4',3,0,'info','ok',20,'[]'),
 (now()-interval '60 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cpu-5',3,0,'error','ok',98,'[{"metric":"cpu_usage_percent","severity":"error","value":98}]'),
 (now()-interval '30 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','cpu-6',3,0,'unknown','unknown',NULL,'[]');
INSERT INTO eval_fixture."job-run" VALUES
 (now()-interval '20 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','terminal',3,'debian-update',
 'dddddddd-dddd-4ddd-8ddd-dddddddddddd','success','2026-01-01T04:00:00Z','2026-01-01T04:00:01Z','2026-01-01T04:00:03Z',2,0,30,0,NULL),
 (now()-interval '10 seconds','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','late-running',3,'debian-update',
 'dddddddd-dddd-4ddd-8ddd-dddddddddddd','running','2026-01-01T04:00:00Z','2026-01-01T04:00:01Z',NULL,NULL,0,30,0,NULL);

DO $$
BEGIN
 IF (SELECT count(*) FROM server_tools_eval.v_latest_config) <> 3
    OR (SELECT event_id FROM server_tools_eval.v_latest_config WHERE device_id LIKE 'bbbbbbbb%') IS DISTINCT FROM 'cfg-b'
 THEN RAISE EXCEPTION 'Invalid snapshot replaced valid snapshot'; END IF;
 IF (SELECT reachability FROM server_tools_eval.v_device_reachability WHERE device_id LIKE 'aaaaaaaa%') IS DISTINCT FROM 'online'
    OR (SELECT reachability FROM server_tools_eval.v_device_reachability WHERE device_id LIKE 'bbbbbbbb%') IS DISTINCT FROM 'offline'
    OR NOT coalesce((SELECT long_term_offline FROM server_tools_eval.v_device_reachability WHERE device_id LIKE 'bbbbbbbb%'),false)
 THEN RAISE EXCEPTION 'Reachability or long-term offline failed'; END IF;
 IF (SELECT count(*) FROM server_tools_eval.v_monitored_services WHERE severity='critical') <> 1
    OR (SELECT observed_state FROM server_tools_eval.v_monitored_services WHERE device_id LIKE 'aaaaaaaa%') IS DISTINCT FROM 'active'
    OR EXISTS (SELECT 1 FROM server_tools_eval.v_current_faults WHERE device_id LIKE 'cccccccc%')
 THEN RAISE EXCEPTION 'Offline service policy failed'; END IF;
 IF (SELECT count(*) FROM server_tools_eval.v_fault_history WHERE service='monitoring-cpu') <> 2
    OR (SELECT count(*) FROM server_tools_eval.v_fault_history WHERE service='monitoring-cpu' AND ended_at IS NULL) <> 1
    OR (SELECT duration_s FROM server_tools_eval.v_fault_history WHERE service='monitoring-cpu' AND ended_at IS NOT NULL) IS DISTINCT FROM 180::bigint
    OR (SELECT errors_24h FROM server_tools_eval.v_fault_frequency WHERE service='monitoring-cpu') IS DISTINCT FROM 2::bigint
 THEN RAISE EXCEPTION 'Incident interval, unknown handling or dedup failed'; END IF;
 IF (SELECT run_status FROM server_tools_eval.v_job_runs) IS DISTINCT FROM 'success'
    OR (SELECT observation_status FROM server_tools_eval.v_job_overview WHERE device_id LIKE 'aaaaaaaa%' AND job_id='monitoring-cpu') IS DISTINCT FROM 'disabled'
 THEN RAISE EXCEPTION 'Job correlation or opt-out failed'; END IF;
END $$;

SELECT eval_fixture.snapshot('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','cfg-b-empty',now()-interval '1 second','[]');
DO $$
BEGIN
 IF EXISTS (SELECT 1 FROM server_tools_eval.v_monitored_services WHERE device_id LIKE 'bbbbbbbb%')
    OR EXISTS (SELECT 1 FROM server_tools_eval.v_current_faults WHERE device_id LIKE 'bbbbbbbb%')
 THEN RAISE EXCEPTION 'Explicit empty configuration did not remove service expectations'; END IF;
 IF server_tools_eval.json_value('"invalid json"'::jsonb) IS NOT NULL
    OR server_tools_eval.valid_snapshot('{}'::jsonb)
 THEN RAISE EXCEPTION 'Malformed JSON handling failed'; END IF;
END $$;
ROLLBACK;

-- A newly created receiver table is discovered by explicit refresh.
CREATE TABLE eval_fixture."monitoring-memory" (time timestamptz,device_id text,event_id text,db_version integer);
SELECT server_tools_eval.refresh_sources('eval_fixture','hyphen');
INSERT INTO eval_fixture."monitoring-memory" VALUES (now(),'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','new-source',3);
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM server_tools_eval.v_valid_events WHERE event_id='new-source')
 THEN RAISE EXCEPTION 'Source refresh failed'; END IF;
END $$;
\echo 'Central evaluation contract checks passed'
