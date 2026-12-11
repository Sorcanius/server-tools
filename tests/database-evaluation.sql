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


-- Synthetic counter fixtures. Source table extensions are test-only.
ALTER TABLE eval_fixture."monitoring-cpu"
  ADD COLUMN scope text, ADD COLUMN boot_id text, ADD COLUMN interval_s integer,
  ADD COLUMN cpu_capacity_cores double precision, ADD COLUMN cpu_usage_usec bigint,
  ADD COLUMN cpu_ticks text;
ALTER TABLE eval_fixture."monitoring-memory"
  ADD COLUMN scope text, ADD COLUMN boot_id text, ADD COLUMN interval_s integer,
  ADD COLUMN collection_status text, ADD COLUMN exit_code integer, ADD COLUMN oom_kill_count bigint;

BEGIN;
INSERT INTO eval_fixture."monitoring-cpu"
 (time,device_id,event_id,db_version,exit_code,category,collection_status,cpu_usage_pct,violations,
  scope,boot_id,interval_s,cpu_capacity_cores,cpu_usage_usec)
SELECT now()-interval '17 minutes'+n*interval '1 minute',
       'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','roll-'||n,3,0,'info','ok',10,'[]',
       'cgroup-v2-visible-root','boot-a',60,2,114000000::bigint*n
FROM generate_series(0,16) n;
-- Invalid observation followed by a counter reset must not clear the fault.
INSERT INTO eval_fixture."monitoring-cpu"
 (time,device_id,event_id,db_version,exit_code,category,collection_status,violations,
  scope,boot_id,interval_s,cpu_capacity_cores,cpu_usage_usec)
VALUES
 (now()-interval '30 seconds','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','invalid',3,0,'unknown','unknown','[]',
 'cgroup-v2-visible-root','boot-a',60,2,NULL);
-- The deliberately contradictory timestamp is tested on another device.
INSERT INTO eval_fixture."monitoring-cpu"
 (time,device_id,event_id,db_version,exit_code,category,collection_status,violations,
  scope,boot_id,interval_s,cpu_capacity_cores,cpu_usage_usec)
VALUES
 (now()-interval '120 seconds','ffffffff-ffff-4fff-8fff-ffffffffffff','dup-a',3,0,'info','ok','[]','cgroup-v2-visible-root','boot-b',60,1,0),
 (now()-interval '120 seconds','ffffffff-ffff-4fff-8fff-ffffffffffff','dup-b',3,0,'info','ok','[]','cgroup-v2-visible-root','boot-b',60,1,10),
 (now()-interval '60 seconds','ffffffff-ffff-4fff-8fff-ffffffffffff','next',3,0,'info','ok','[]','cgroup-v2-visible-root','boot-b',60,1,60000000);
INSERT INTO eval_fixture."monitoring-memory"
 (time,device_id,event_id,db_version,scope,boot_id,interval_s,collection_status,exit_code,oom_kill_count)
VALUES
 (now()-interval '9 minutes','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','oom-0',3,'system','boot-a',60,'ok',0,10),
 (now()-interval '8 minutes','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','oom-1',3,'system','boot-a',60,'ok',0,12),
 (now()-interval '8 minutes','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','oom-1',3,'system','boot-a',60,'ok',0,12),
 (now()-interval '5 minutes','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','oom-2',3,'system','boot-a',60,'ok',0,13),
 (now()-interval '4 minutes','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','oom-3',3,'system','boot-b',60,'ok',0,50),
 (now()-interval '3 minutes','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','oom-4',3,'system','boot-b',60,'ok',0,1),
 (now()-interval '2 minutes','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','oom-5',3,'system','boot-b',60,'unknown',0,NULL),
 (now()-interval '1 minute','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','oom-6',3,'system','boot-b',60,'ok',0,9);
DO $$
BEGIN
 IF (SELECT usage_pct FROM server_tools_eval.v_cpu_rolling WHERE event_id='roll-16' AND window_s=900) IS DISTINCT FROM 95::numeric
    OR (SELECT severity_rank FROM server_tools_eval.v_cpu_rolling WHERE event_id='roll-16' AND window_s=900) IS DISTINCT FROM 3
    OR (SELECT severity_rank FROM server_tools_eval.v_cpu_rolling WHERE event_id='roll-16' AND window_s=300) IS DISTINCT FROM 1
    OR (SELECT severity_rank FROM server_tools_eval.v_cpu_rolling WHERE event_id='roll-16' AND window_s=60) IS DISTINCT FROM 1
 THEN RAISE EXCEPTION 'CPU weighted rolling thresholds failed'; END IF;
 IF EXISTS (SELECT 1 FROM server_tools_eval.v_cpu_rolling WHERE event_id='invalid' AND usage_pct IS NOT NULL)
    OR EXISTS (SELECT 1 FROM server_tools_eval.v_cpu_counter_intervals WHERE device_id LIKE 'ffffffff%')
    OR NOT EXISTS (SELECT 1 FROM server_tools_eval.v_fault_history WHERE metric='cpu_usage_rolling' AND ended_at IS NULL AND peak_severity_rank=3)
 THEN RAISE EXCEPTION 'Invalid counter coverage or retained fault failed'; END IF;
 IF (SELECT count(*) FROM server_tools_eval.v_oom_events) <> 2
    OR (SELECT sum(kill_count) FROM server_tools_eval.v_oom_events) IS DISTINCT FROM 3::numeric
    OR (SELECT detection_gap FROM server_tools_eval.v_oom_events WHERE event_id='oom-2') IS DISTINCT FROM true
    OR EXISTS (SELECT 1 FROM server_tools_eval.v_current_faults WHERE metric LIKE 'oom%')
 THEN RAISE EXCEPTION 'OOM baseline, reset, gap or dedup failed'; END IF;
 IF server_tools_eval.cpu_tick_delta(
    '{"user":0,"nice":0,"system":0,"idle":0,"iowait":0,"irq":0,"softirq":0,"steal":0}'::jsonb,
    '{"user":80,"nice":0,"system":0,"idle":10,"iowait":5,"irq":0,"softirq":0,"steal":5}'::jsonb)
    IS DISTINCT FROM ARRAY[80,100]::numeric[]
 THEN RAISE EXCEPTION 'Host CPU tick semantics failed'; END IF;
END $$;
ROLLBACK;
\echo 'Central counter evaluation checks passed'


-- Independent synthetic PVE observers. No actual infrastructure data.
CREATE TABLE eval_fixture."monitoring-proxmox" (
    time timestamptz,device_id text,event_id text,db_version integer,exit_code integer,
    collection_status text,cluster_id text,component_status text,quorate boolean,
    violations text,nodes text,guests text,ha text,ceph text,tasks text
);
CREATE TABLE eval_fixture."monitoring-proxmox-storage" (
    time timestamptz,device_id text,event_id text,db_version integer,exit_code integer,
    collection_status text,cluster_id text,component_status text,quorate boolean,
    violations text,storages text
);
SELECT server_tools_eval.refresh_sources('eval_fixture','hyphen');
BEGIN;
INSERT INTO eval_fixture."monitoring-proxmox"
 (time,device_id,event_id,db_version,exit_code,collection_status,cluster_id,component_status,
 quorate,violations,nodes,guests,ha,tasks)
VALUES
 (now()-interval '10 minutes','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','pve-a1',3,0,'ok','test-cluster',
 '{"cluster":"ok","resources":"ok","ha":"ok","tasks":"ok"}',true,
 '[{"metric":"node_online","target":"node-x","node":"node-x","severity":"error","value":false}]',
 '[{"name":"node-x","online":false}]',
 '[{"vmid":100,"type":"lxc","name":"fixture","node":"node-x","uid":"guest-uid"}]','[]',
 '[{"upid":"UPID:fixture","task_node":"node-x","task_type":"vzmigrate","guest_id":"100","start_epoch_s":1,"end_epoch_s":null,"outcome":"running"}]'),
 (now()-interval '9 minutes','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','pve-b1',3,0,'ok','test-cluster',
 '{"cluster":"ok","resources":"ok","ha":"ok","tasks":"partial"}',true,
 '[{"metric":"node_online","target":"node-x","node":"node-x","severity":"error","value":false}]',
 '[{"name":"node-x","online":false}]',
 '[{"vmid":100,"type":"lxc","name":"fixture","node":"node-y","uid":"guest-uid"}]','[]',
 '[{"upid":"UPID:fixture","task_node":"node-x","task_type":"vzmigrate","guest_id":"100","start_epoch_s":1,"end_epoch_s":2,"outcome":"ok"}]'),
 (now()-interval '8 minutes','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','pve-partial',3,0,'partial','test-cluster',
 '{"cluster":"unknown","resources":"ok","ha":"unknown","tasks":"unknown"}',null,'[]',
 null,'[]',null,null),
 (now()-interval '7 minutes','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','pve-recovered',3,0,'ok','test-cluster',
 '{"cluster":"ok","resources":"ok","ha":"ok","tasks":"ok"}',true,'[]',
 '[{"name":"node-x","online":true}]',
 '[{"vmid":100,"type":"lxc","name":"fixture","node":"node-y","uid":"guest-uid"}]','[]','[]'),
 (now()-interval '7 minutes'+interval '1 second','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','pve-recur',3,0,'ok','test-cluster',
 '{"cluster":"ok","resources":"ok","ha":"ok","tasks":"ok"}',true,
 '[{"metric":"node_online","target":"node-x","node":"node-x","severity":"error","value":false}]',
 '[{"name":"node-x","online":false}]','[]','[]','[]'),
 (now()-interval '7 minutes'+interval '1 second','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','pve-tie',3,0,'ok','test-cluster',
 '{"cluster":"ok","resources":"ok","ha":"ok","tasks":"ok"}',true,'[]',
 '[{"name":"node-x","online":true}]','[]','[]','[]');
-- A repeated identical MQTT event cannot create another observation.
INSERT INTO eval_fixture."monitoring-proxmox"
SELECT * FROM eval_fixture."monitoring-proxmox" WHERE event_id='pve-b1';

INSERT INTO eval_fixture."monitoring-proxmox"
 (time,device_id,event_id,db_version,exit_code,collection_status,cluster_id,component_status,
 quorate,violations,ceph)
VALUES
 (now()-interval '6 minutes','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','ceph-fault',3,0,'ok','test-cluster',
 '{"cluster":"ok","ceph_status":"ok"}',true,
 '[{"metric":"ceph_health","target":"osd.7","node":"node-y","severity":"warning","value":"CHECK_A"},{"metric":"ceph_health","target":"osd.7","node":"node-y","severity":"error","value":"CHECK_B"}]',
 '{"health":"HEALTH_ERR","checks":[{"code":"CHECK_A","severity":"HEALTH_WARN","muted":false,"osd_ids":[7]},{"code":"CHECK_B","severity":"HEALTH_ERR","muted":false,"osd_ids":[7]}]}'),
 (now()-interval '5 minutes','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','ceph-unknown',3,0,'partial','test-cluster',
 '{"cluster":"ok","ceph_status":"unknown"}',true,'[]',null),
 (now()-interval '4 minutes','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','ceph-recovered-a',3,0,'ok','test-cluster',
 '{"cluster":"ok","ceph_status":"ok"}',true,
 '[{"metric":"ceph_health","target":"osd.7","node":"node-y","severity":"error","value":"CHECK_B"}]',
 '{"health":"HEALTH_ERR","checks":[{"code":"CHECK_B","severity":"HEALTH_ERR","muted":false,"osd_ids":[7]}]}');

INSERT INTO eval_fixture."monitoring-proxmox-storage"
VALUES
 (now()-interval '3 minutes','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','storage-a',3,0,'ok','test-cluster',
 '{"cluster":"ok","resources":"ok"}',false,
 '[{"metric":"quorum","target":"test-cluster","severity":"critical","value":false},{"metric":"storage_availability","target":"test-store","node":"node-x","severity":"error","value":"offline"}]',
 '[{"storage":"test-store","node":"node-x","status":"offline"}]'),
 (now()-interval '2 minutes','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','storage-b',3,0,'ok','test-cluster',
 '{"cluster":"ok","resources":"ok"}',true,'[]',
 '[{"storage":"test-store","node":"node-y","status":"available"}]');
-- Another node's healthy storage cannot clear node-x's storage fault.

DO $$
BEGIN
 IF (SELECT count(*) FROM server_tools_eval.v_pve_fault_history WHERE metric='node_online')<>2
    OR (SELECT duration_s FROM server_tools_eval.v_pve_fault_history
        WHERE metric='node_online' AND ended_at IS NOT NULL) IS DISTINCT FROM 180::bigint
    OR (SELECT recovery_observer_id FROM server_tools_eval.v_pve_fault_history
        WHERE metric='node_online' AND ended_at IS NOT NULL) IS DISTINCT FROM 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
    OR (SELECT count(*) FROM server_tools_eval.v_pve_current_faults WHERE metric='node_online')<>1
    OR NOT EXISTS (SELECT 1 FROM server_tools_eval.v_pve_fault_points WHERE metric='node_online' AND contradictory)
 THEN RAISE EXCEPTION 'PVE observer consolidation/recovery/tie failed'; END IF;
 IF (SELECT count(*) FROM server_tools_eval.v_pve_current_faults WHERE metric='ceph_health')<>1
    OR (SELECT fault_code FROM server_tools_eval.v_pve_current_faults WHERE metric='ceph_health') IS DISTINCT FROM 'CHECK_B'
    OR (SELECT affected_node FROM server_tools_eval.v_pve_current_faults WHERE metric='ceph_health') IS DISTINCT FROM 'node-y'
 THEN RAISE EXCEPTION 'Ceph independent check recovery failed'; END IF;
 IF EXISTS (SELECT 1 FROM server_tools_eval.v_pve_current_faults WHERE metric='quorum')
    OR NOT EXISTS (SELECT 1 FROM server_tools_eval.v_pve_current_faults WHERE metric='storage_availability' AND affected_node='node-x')
 THEN RAISE EXCEPTION 'Quorum or node-scoped storage recovery failed'; END IF;
 IF (SELECT count(*) FROM server_tools_eval.v_pve_tasks)<>1
    OR (SELECT outcome FROM server_tools_eval.v_pve_tasks) IS DISTINCT FROM 'ok'
    OR (SELECT count(*) FROM server_tools_eval.v_pve_guest_placement_changes)<>1
    OR (SELECT observed_node FROM server_tools_eval.v_pve_guest_placement_changes) IS DISTINCT FROM 'node-y'
 THEN RAISE EXCEPTION 'PVE task or guest placement dedup failed'; END IF;
 IF EXISTS (SELECT 1 FROM server_tools_eval.v_current_faults WHERE service LIKE 'monitoring-proxmox%')
 THEN RAISE EXCEPTION 'Observer device incorrectly attributed a PVE target fault'; END IF;
END $$;
ROLLBACK;
\echo 'Central Proxmox consolidation checks passed'


-- Cron evaluation and real slot chronology including DST.
DO $$
BEGIN
 IF server_tools_eval.cron_values('1-59/5',0,59)
    IS DISTINCT FROM ARRAY[1,6,11,16,21,26,31,36,41,46,51,56]
    OR server_tools_eval.cron_values('1,70',0,59) IS NOT NULL
 THEN RAISE EXCEPTION 'Cron range validation failed'; END IF;
 IF ARRAY(SELECT s FROM server_tools_eval.next_cron_slots('0 0 2 * 1','UTC','2026-01-01 00:00+00',2) s)
    IS DISTINCT FROM ARRAY['2026-01-02 00:00+00'::timestamptz,'2026-01-05 00:00+00'::timestamptz]
 THEN RAISE EXCEPTION 'Cron DOM/DOW OR failed'; END IF;
 IF ARRAY(SELECT s FROM server_tools_eval.next_cron_slots('30 2 * * *','Europe/Berlin','2026-03-28 02:00+00',1) s)
    IS DISTINCT FROM ARRAY['2026-03-30 00:30+00'::timestamptz]
 THEN RAISE EXCEPTION 'Nonexistent DST slot not skipped'; END IF;
 IF ARRAY(SELECT s FROM server_tools_eval.next_cron_slots('30 2 * * *','Europe/Berlin','2026-10-24 23:00+00',2) s)
    IS DISTINCT FROM ARRAY['2026-10-25 00:30+00'::timestamptz,'2026-10-25 01:30+00'::timestamptz]
 THEN RAISE EXCEPTION 'Repeated DST slot missing'; END IF;
END $$;

BEGIN;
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
INSERT INTO eval_fixture.heartbeat
SELECT now()-n*interval '1 minute','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','expect-hb-'||n,
       3,'online.example','online','development',60,0,'heartbeat'
FROM generate_series(0,30) n;
INSERT INTO eval_fixture.heartbeat VALUES
 (now()-interval '30 minutes','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','expect-offline',3,'offline.example','offline','development',60,0,'heartbeat');
SELECT eval_fixture.snapshot('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','expect-a-old',
 now()-interval '25 minutes','[]');
SELECT eval_fixture.snapshot('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','expect-a-repeat',
 now()-interval '1 minute','[]');
SELECT eval_fixture.snapshot('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','expect-b',
 now()-interval '25 minutes','[]');
DO $$
BEGIN
 IF (SELECT effective_since FROM server_tools_eval.v_job_config_epochs
     WHERE device_id LIKE 'aaaaaaaa%' AND job_id='monitoring-services')
    IS DISTINCT FROM now()-interval '25 minutes'
 THEN RAISE EXCEPTION 'Periodic snapshot reset monitoring epoch'; END IF;
 IF (SELECT report_status FROM server_tools_eval.v_job_missing_status
     WHERE device_id LIKE 'aaaaaaaa%' AND job_id='monitoring-services') IS DISTINCT FROM 'error'
    OR (SELECT report_status FROM server_tools_eval.v_job_missing_status
     WHERE device_id LIKE 'bbbbbbbb%' AND job_id='monitoring-services') IS DISTINCT FROM 'unconfirmed'
    OR (SELECT report_status FROM server_tools_eval.v_job_missing_status
     WHERE device_id LIKE 'aaaaaaaa%' AND job_id='monitoring-cpu') IS DISTINCT FROM 'disabled'
    OR NOT EXISTS (SELECT 1 FROM server_tools_eval.v_current_faults
     WHERE device_id LIKE 'aaaaaaaa%' AND metric='missing_report' AND target='monitoring-services' AND severity_rank=2)
    OR EXISTS (SELECT 1 FROM server_tools_eval.v_current_faults
     WHERE device_id LIKE 'bbbbbbbb%' AND metric='missing_report')
 THEN RAISE EXCEPTION 'Missing-job alert, disabled or offline suppression failed'; END IF;
END $$;
INSERT INTO eval_fixture."monitoring-services" VALUES
 (now(),'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','expect-result',3,0,'not_configured','[]','[]');
DO $$
BEGIN
 IF (SELECT report_status FROM server_tools_eval.v_job_missing_status
     WHERE device_id LIKE 'aaaaaaaa%' AND job_id='monitoring-services') IS DISTINCT FROM 'on_schedule'
    OR EXISTS (SELECT 1 FROM server_tools_eval.v_current_faults
     WHERE device_id LIKE 'aaaaaaaa%' AND metric='missing_report' AND target='monitoring-services')
 THEN RAISE EXCEPTION 'Received job result did not resolve missing report'; END IF;
END $$;
ROLLBACK;

-- A timeout is a technical failure; later skips must not clear it.
BEGIN;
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
SELECT eval_fixture.snapshot('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','tech-config',now()-interval '1 day','[]');
INSERT INTO eval_fixture."job-run" VALUES
 (now()-interval '3 minutes','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','tech-fail',3,'debian-update',
 'dddddddd-dddd-4ddd-8ddd-dddddddddddd','timeout','2026-01-01T04:00:00Z','2026-01-01T04:00:01Z','2026-01-01T04:10:01Z',600,600,30,124,'timeout-exit-code'),
 (now()-interval '2 minutes','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','tech-skip',3,'debian-update',
 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','skipped','2026-01-02T04:00:00Z',NULL,'2026-01-02T04:00:01Z',NULL,600,30,0,'already-running');
DO $$
BEGIN
 IF (SELECT run_status FROM server_tools_eval.v_job_technical_faults) IS DISTINCT FROM 'timeout'
 THEN RAISE EXCEPTION 'Skip cleared technical failure'; END IF;
END $$;
INSERT INTO eval_fixture."job-run" VALUES
 (now()-interval '1 minute','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','tech-recovery',3,'debian-update',
 'ffffffff-ffff-4fff-8fff-ffffffffffff','success','2026-01-03T04:00:00Z','2026-01-03T04:00:01Z','2026-01-03T04:00:10Z',9,600,30,0,NULL);
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM server_tools_eval.v_job_technical_faults)
 THEN RAISE EXCEPTION 'Successful terminal result did not close technical failure'; END IF;
END $$;
ROLLBACK;
\echo 'Central job expectation checks passed'
