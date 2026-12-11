-- Consolidate independent PVE observers by observed target, not sender.
CREATE OR REPLACE VIEW server_tools_eval.v_pve_samples AS
SELECT DISTINCT ON (device_id,service,event_id)
       device_id AS observer_id,service,event_id,event_time,body->>'cluster_id' AS cluster_id,
       server_tools_eval.json_value(body->'component_status') AS components,body
FROM server_tools_eval.v_valid_events
WHERE service IN ('monitoring-proxmox','monitoring-proxmox-storage')
  AND body->>'exit_code'='0' AND body->>'collection_status' IN ('ok','partial')
  AND nullif(body->>'cluster_id','') IS NOT NULL
  AND jsonb_typeof(server_tools_eval.json_value(body->'component_status'))='object'
  AND jsonb_typeof(server_tools_eval.json_value(body->'violations'))='array'
ORDER BY device_id,service,event_id,event_time DESC,body::text DESC;

-- HA placement is an attribute, not a fault identity. Storage is node-local.
-- Ceph check code is part of the key; OSD-to-node attribution is kept too.
-- Quorum reports from fast and storage collectors share one cluster-level key.
CREATE OR REPLACE VIEW server_tools_eval.v_pve_fault_reports AS
WITH raw AS (
    SELECT e.cluster_id,e.observer_id,e.event_id,e.event_time,e.service,
           v->>'metric' AS metric,v->>'target' AS target,
           CASE WHEN v->>'metric'='ceph_health' THEN coalesce(v->>'value','') ELSE '' END AS fault_code,
           CASE WHEN v->>'metric' IN ('storage_availability','ceph_health')
                THEN coalesce(v->>'node','') ELSE '' END AS node_key,
           nullif(v->>'node','') AS affected_node,
           CASE v->>'severity' WHEN 'warning' THEN 1 WHEN 'error' THEN 2 WHEN 'critical' THEN 3 END AS severity_rank
    FROM server_tools_eval.v_pve_samples e
    CROSS JOIN LATERAL jsonb_array_elements(server_tools_eval.as_array(e.body->'violations')) v
    WHERE v->>'metric' IN ('quorum','node_online','ha_service','ceph_health','storage_availability')
      AND nullif(v->>'target','') IS NOT NULL
      AND v->>'severity' IN ('warning','error','critical')
      AND (v->>'metric' NOT IN ('ceph_health','storage_availability','node_online','ha_service')
           OR (v->>'metric'='storage_availability' AND e.service='monitoring-proxmox-storage')
           OR (v->>'metric'<>'storage_availability' AND e.service='monitoring-proxmox'))
)
SELECT DISTINCT ON (cluster_id,metric,target,fault_code,node_key,observer_id,service,event_id)
       cluster_id,metric,target,fault_code,node_key,observer_id,service,event_id,event_time,affected_node,severity_rank
FROM raw
ORDER BY cluster_id,metric,target,fault_code,node_key,observer_id,service,event_id,severity_rank DESC,affected_node DESC NULLS LAST;

-- Negative evidence must be authoritative for that particular object/check.
-- Absence from a partial snapshot never closes a fault.
CREATE OR REPLACE FUNCTION server_tools_eval.pve_normal(
    metric text,target text,fault_code text,node_key text,svc text,components jsonb,body jsonb)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
    item jsonb;
    raw jsonb;
    checks jsonb;
    osds jsonb;
    found_check boolean := false;
BEGIN
    IF metric='quorum' THEN
        RETURN coalesce(components->>'cluster'='ok' AND body->>'quorate' IN ('true','1'),false);
    END IF;
    IF metric='node_online' AND svc='monitoring-proxmox' AND components->>'cluster'='ok' THEN
        FOR item IN SELECT value FROM jsonb_array_elements(server_tools_eval.as_array(body->'nodes')) LOOP
            IF item->>'name'=target THEN RETURN coalesce(item->>'online' IN ('true','1'),false); END IF;
        END LOOP;
    ELSIF metric='ha_service' AND svc='monitoring-proxmox' AND components->>'ha'='ok' THEN
        FOR item IN SELECT value FROM jsonb_array_elements(server_tools_eval.as_array(body->'ha')) LOOP
            IF item->>'type'='service' AND item->>'sid'=target THEN
                -- Only explicit stable state, not transitional or absent HA records.
                RETURN coalesce((item->>'request_state'='started' AND item->>'state'='started')
                    OR (item->>'request_state' IN ('stopped','disabled') AND item->>'state'='stopped'),false);
            END IF;
        END LOOP;
    ELSIF metric='storage_availability' AND svc='monitoring-proxmox-storage'
          AND components->>'resources'='ok' AND components->>'cluster'='ok' THEN
        FOR item IN SELECT value FROM jsonb_array_elements(server_tools_eval.as_array(body->'storages')) LOOP
            IF item->>'storage'=target AND item->>'node'=node_key THEN
                RETURN coalesce(item->>'status' IN ('available','online','active'),false);
            END IF;
        END LOOP;
    ELSIF metric='ceph_health' AND svc='monitoring-proxmox' AND components->>'ceph_status'='ok' THEN
        raw := server_tools_eval.json_value(body->'ceph');
        checks := raw->'checks';
        IF jsonb_typeof(checks) IS DISTINCT FROM 'array'
           OR NOT coalesce(raw->>'health' IN ('HEALTH_OK','HEALTH_WARN','HEALTH_ERR'),false) THEN RETURN false; END IF;
        -- Unknown check structure is not an authoritative negative.
        IF EXISTS (SELECT 1 FROM jsonb_array_elements(checks) x
                   WHERE jsonb_typeof(x) IS DISTINCT FROM 'object'
                     OR nullif(x->>'code','') IS NULL
                     OR jsonb_typeof(x->'osd_ids') IS DISTINCT FROM 'array'
                     OR NOT coalesce(x->>'severity' IN ('HEALTH_WARN','HEALTH_ERR','HEALTH_OK'),false)) THEN
            RETURN false;
        END IF;
        IF target='cluster' AND fault_code IN ('HEALTH_WARN','HEALTH_ERR') THEN
            RETURN raw->>'health'='HEALTH_OK';
        END IF;
        -- For OSD-specific incidents, lack of the check in an otherwise valid
        -- health response can close it even if the topology lookup is unavailable.
        FOR item IN SELECT value FROM jsonb_array_elements(checks) LOOP
            IF item->>'code'=fault_code THEN
                found_check := true;
                IF item->>'muted'='true' OR item->>'severity'='HEALTH_OK' THEN RETURN true; END IF;
                IF target ~ '^osd[.][0-9]+$' THEN
                    osds := item->'osd_ids';
                    -- No mapped OSD detail is ambiguous, not evidence of recovery.
                    IF jsonb_array_length(osds)=0 THEN RETURN false; END IF;
                    RETURN NOT EXISTS (SELECT 1 FROM jsonb_array_elements_text(osds) o
                                       WHERE o=substring(target FROM 5));
                END IF;
                RETURN false;
            END IF;
        END LOOP;
        RETURN NOT found_check;
    END IF;
    RETURN false;
END;
$$;

CREATE OR REPLACE VIEW server_tools_eval.v_pve_fault_points AS
WITH keys AS (
    SELECT cluster_id,metric,target,fault_code,node_key,min(event_time) AS first_fault
    FROM server_tools_eval.v_pve_fault_reports
    GROUP BY cluster_id,metric,target,fault_code,node_key
), observations AS (
    SELECT k.cluster_id,k.metric,k.target,k.fault_code,k.node_key,
           e.event_time,e.observer_id,e.service,e.event_id,
           coalesce(r.affected_node,nullif(k.node_key,'')) AS affected_node,
           coalesce(r.severity_rank,0) AS severity_rank
    FROM keys k
    JOIN server_tools_eval.v_pve_samples e ON e.cluster_id=k.cluster_id AND e.event_time>=k.first_fault
    LEFT JOIN server_tools_eval.v_pve_fault_reports r
      ON r.cluster_id=k.cluster_id AND r.metric=k.metric AND r.target=k.target
     AND r.fault_code=k.fault_code AND r.node_key=k.node_key
     AND r.observer_id=e.observer_id AND r.service=e.service AND r.event_id=e.event_id
    WHERE r.severity_rank IS NOT NULL OR server_tools_eval.pve_normal(
        k.metric,k.target,k.fault_code,k.node_key,e.service,e.components,e.body)
), ties AS (
    SELECT *,min(severity_rank) OVER w AS min_rank,max(severity_rank) OVER w AS max_rank,
           count(*) OVER w AS observation_count,
           row_number() OVER (PARTITION BY cluster_id,metric,target,fault_code,node_key,event_time
                              ORDER BY severity_rank DESC,observer_id DESC,service DESC,event_id DESC) AS position
    FROM observations
    WINDOW w AS (PARTITION BY cluster_id,metric,target,fault_code,node_key,event_time)
)
SELECT cluster_id,metric,target,fault_code,node_key,event_time,observer_id,service,event_id,
       affected_node,severity_rank,(min_rank<>max_rank) AS contradictory,observation_count
FROM ties WHERE position=1;

-- An equal-time conflict has no provable temporal ordering. Keep the more
-- severe observation at that timestamp, mark contradiction, and expose raw
-- observer reports. A newer valid point (even one second later) wins.
CREATE OR REPLACE VIEW server_tools_eval.v_pve_fault_history AS
WITH points AS (
    SELECT *,
       count(*) FILTER (WHERE severity_rank=0) OVER (
         PARTITION BY cluster_id,metric,target,fault_code,node_key ORDER BY event_time
         ROWS UNBOUNDED PRECEDING) AS episode,
       min(event_time) FILTER (WHERE severity_rank=0) OVER (
         PARTITION BY cluster_id,metric,target,fault_code,node_key ORDER BY event_time
         ROWS BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING) AS next_normal
    FROM server_tools_eval.v_pve_fault_points
), episodes AS (
    SELECT cluster_id,metric,target,fault_code,node_key,episode,min(event_time) AS started_at,
           max(event_time) AS last_fault_at,min(next_normal) AS ended_at,
           max(severity_rank) AS peak_severity_rank,
           min(event_time) FILTER (WHERE severity_rank>=2) AS first_error_at,
           (array_agg(severity_rank ORDER BY event_time DESC))[1] AS last_severity_rank,
           (array_agg(observer_id ORDER BY event_time))[1] AS start_observer_id,
           (array_agg(observer_id ORDER BY event_time DESC))[1] AS last_fault_observer_id,
           (array_agg(affected_node ORDER BY event_time DESC))[1] AS affected_node,
           bool_or(contradictory) AS had_conflicting_observations
    FROM points WHERE severity_rank>0
    GROUP BY cluster_id,metric,target,fault_code,node_key,episode
)
SELECT e.cluster_id,e.metric,e.target,e.fault_code,e.node_key,e.affected_node,
       e.started_at,e.last_fault_at,e.ended_at,
       extract(epoch FROM coalesce(e.ended_at,CURRENT_TIMESTAMP)-e.started_at)::bigint AS duration_s,
       e.peak_severity_rank,e.last_severity_rank,e.first_error_at,
       CASE e.peak_severity_rank WHEN 1 THEN 'warning' WHEN 2 THEN 'error' WHEN 3 THEN 'critical' END AS peak_severity,
       e.start_observer_id,e.last_fault_observer_id,r.observer_id AS recovery_observer_id,
       e.had_conflicting_observations
FROM episodes e
LEFT JOIN server_tools_eval.v_pve_fault_points r
  ON r.cluster_id=e.cluster_id AND r.metric=e.metric AND r.target=e.target
 AND r.fault_code=e.fault_code AND r.node_key=e.node_key AND r.event_time=e.ended_at;

CREATE OR REPLACE VIEW server_tools_eval.v_pve_current_faults AS
SELECT h.*,CASE last_severity_rank WHEN 1 THEN 'warning' WHEN 2 THEN 'error' WHEN 3 THEN 'critical' END AS severity
FROM server_tools_eval.v_pve_fault_history h WHERE ended_at IS NULL;

CREATE OR REPLACE VIEW server_tools_eval.v_pve_fault_frequency AS
SELECT cluster_id,metric,target,fault_code,node_key,
       count(*) FILTER (WHERE first_error_at>CURRENT_TIMESTAMP-interval '24 hours') AS errors_24h,
       count(*) FILTER (WHERE first_error_at>CURRENT_TIMESTAMP-interval '7 days') AS errors_7d
FROM server_tools_eval.v_pve_fault_history
GROUP BY cluster_id,metric,target,fault_code,node_key;

-- Object observations retain their own component-level validity. The newest
-- reported valid object wins; disappearance is not fabricated as deletion.
CREATE OR REPLACE VIEW server_tools_eval.v_pve_object_observations AS
SELECT e.cluster_id,e.observer_id,e.event_id,e.event_time,o.object_type,o.object_key,
       o.node_key,o.item
FROM server_tools_eval.v_pve_samples e
CROSS JOIN LATERAL (
    SELECT 'node'::text AS object_type,n->>'name' AS object_key,''::text AS node_key,n AS item
    FROM jsonb_array_elements(server_tools_eval.as_array(e.body->'nodes')) n
    WHERE e.service='monitoring-proxmox' AND e.components->>'cluster'='ok'
      AND n->>'online' IN ('true','false','1','0')
    UNION ALL
    SELECT 'guest',g->>'vmid','',g
    FROM jsonb_array_elements(server_tools_eval.as_array(e.body->'guests')) g
    WHERE e.service='monitoring-proxmox' AND e.components->>'resources'='ok'
      AND g->>'type' IN ('qemu','lxc') AND nullif(g->>'node','') IS NOT NULL
    UNION ALL
    SELECT 'storage',s->>'storage',s->>'node',s
    FROM jsonb_array_elements(server_tools_eval.as_array(e.body->'storages')) s
    WHERE e.service='monitoring-proxmox-storage' AND e.components->>'resources'='ok'
    UNION ALL
    SELECT 'ha-service',h->>'sid','',h
    FROM jsonb_array_elements(server_tools_eval.as_array(e.body->'ha')) h
    WHERE e.service='monitoring-proxmox' AND e.components->>'ha'='ok' AND h->>'type'='service'
    UNION ALL
    SELECT 'osd',d->>'id','',d
    FROM jsonb_array_elements(server_tools_eval.as_array(server_tools_eval.json_value(e.body->'ceph')->'osds')) d
    WHERE e.service='monitoring-proxmox' AND e.components->>'ceph_tree'='ok'
) o
WHERE nullif(o.object_key,'') IS NOT NULL AND o.node_key IS NOT NULL;

CREATE OR REPLACE VIEW server_tools_eval.v_pve_latest_objects AS
SELECT DISTINCT ON (cluster_id,object_type,object_key,node_key)
       cluster_id,object_type,object_key,node_key,observer_id,event_id,event_time,item
FROM server_tools_eval.v_pve_object_observations
ORDER BY cluster_id,object_type,object_key,node_key,event_time DESC,observer_id DESC,event_id DESC,item::text DESC;

-- Placement transitions are observations, not proof that a migration task ran.
CREATE OR REPLACE VIEW server_tools_eval.v_pve_guest_placement_changes AS
WITH same_time AS (
    SELECT *,count(*) OVER w AS observation_count,
           min(item->>'node') OVER w IS DISTINCT FROM max(item->>'node') OVER w AS contradictory,
           row_number() OVER (PARTITION BY cluster_id,object_key,event_time
                              ORDER BY observer_id DESC,event_id DESC,item::text DESC) AS position
    FROM server_tools_eval.v_pve_object_observations WHERE object_type='guest'
    WINDOW w AS (PARTITION BY cluster_id,object_key,event_time)
), valid AS (
    SELECT *,lag(item->>'node') OVER w AS previous_node,
           lag(item->>'uid') OVER w AS previous_uid,
           lag(item->>'type') OVER w AS previous_type,
           lag(observer_id) OVER w AS previous_observer_id,
           lag(event_time) OVER w AS previous_time
    FROM same_time WHERE position=1 AND NOT contradictory
    WINDOW w AS (PARTITION BY cluster_id,object_key ORDER BY event_time)
)
SELECT cluster_id,object_key AS vmid,item->>'type' AS guest_type,item->>'name' AS guest_name,
       previous_node,item->>'node' AS observed_node,
       previous_time,event_time AS observed_at,previous_observer_id,observer_id,event_id
FROM valid
WHERE previous_node IS NOT NULL AND previous_node<>item->>'node'
  AND previous_type=item->>'type'
  AND previous_uid IS NOT DISTINCT FROM item->>'uid';

CREATE OR REPLACE VIEW server_tools_eval.v_pve_tasks AS
WITH reports AS (
    SELECT e.cluster_id,e.observer_id,e.event_id,e.event_time,t->>'upid' AS upid,t AS item
    FROM server_tools_eval.v_pve_samples e
    CROSS JOIN LATERAL jsonb_array_elements(server_tools_eval.as_array(e.body->'tasks')) t
    WHERE e.service='monitoring-proxmox' AND e.components->>'tasks' IN ('ok','partial')
      AND nullif(t->>'upid','') IS NOT NULL AND t->>'outcome' IN ('running','ok','error')
      AND server_tools_eval.number(t->>'start_epoch_s')>=0
      AND (t->>'outcome'='running' OR
           server_tools_eval.number(t->>'end_epoch_s')>=server_tools_eval.number(t->>'start_epoch_s'))
)
SELECT DISTINCT ON (cluster_id,upid)
       cluster_id,upid,observer_id,event_id,event_time,
       item->>'task_node' AS task_node,item->>'task_type' AS task_type,item->>'guest_id' AS guest_id,
       server_tools_eval.number(item->>'start_epoch_s') AS start_epoch_s,
       server_tools_eval.number(item->>'end_epoch_s') AS end_epoch_s,item->>'outcome' AS outcome
FROM reports
ORDER BY cluster_id,upid,event_time DESC,(item->>'outcome'<>'running') DESC,observer_id DESC,event_id DESC,item::text DESC;
