-- PostgreSQL 14+; also works with TimescaleDB source hypertables.
-- All objects created here belong to the separate receiver-side evaluation schema.
CREATE OR REPLACE FUNCTION server_tools_eval.refresh_sources(source_schema text, source_naming text)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER AS $$
DECLARE
    svc text;
    tbl text;
    rel regclass;
    parts text[] := ARRAY[]::text[];
BEGIN
    IF source_schema IS NULL OR source_schema = 'server_tools_eval'
       OR NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = source_schema)
       OR source_naming IS NULL OR source_naming NOT IN ('hyphen', 'underscore') THEN
        RAISE EXCEPTION 'Invalid source schema or naming convention';
    END IF;
    FOREACH svc IN ARRAY ARRAY[
        'heartbeat','config-snapshot','job-run','debian-update','mount-check',
        'project-zomboid','pv-forecast','server-tools-launcher','monitoring-cpu',
        'monitoring-memory','monitoring-io','monitoring-services','monitoring-filesystem',
        'monitoring-system','monitoring-raid','monitoring-smart','monitoring-inventory',
        'monitoring-proxmox','monitoring-proxmox-storage','action-history'
    ] LOOP
        tbl := CASE WHEN source_naming = 'underscore' THEN replace(svc, '-', '_') ELSE svc END;
        rel := to_regclass(format('%I.%I', source_schema, tbl));
        IF rel IS NULL THEN
            CONTINUE;
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = rel AND attname = 'time' AND NOT attisdropped
              AND atttypid = 'timestamptz'::regtype
        ) THEN
            RAISE EXCEPTION 'Source %.% must have a timestamptz time column', source_schema, tbl;
        END IF;
        parts := array_append(parts, format(
            'SELECT %L::text AS service, t.time AS event_time,
                    to_jsonb(t)->>''device_id'' AS device_id,
                    to_jsonb(t)->>''event_id'' AS event_id,
                    to_jsonb(t) AS body
             FROM %I.%I t', svc, source_schema, tbl));
    END LOOP;
    IF cardinality(parts) = 0 THEN
        parts := ARRAY['SELECT NULL::text AS service, NULL::timestamptz AS event_time,
                           NULL::text AS device_id, NULL::text AS event_id,
                           NULL::jsonb AS body WHERE false'];
    END IF;
    EXECUTE 'CREATE OR REPLACE VIEW server_tools_eval.v_events AS ' ||
            array_to_string(parts, ' UNION ALL ');
END;
$$;

CREATE OR REPLACE FUNCTION server_tools_eval.json_value(value jsonb)
RETURNS jsonb LANGUAGE plpgsql IMMUTABLE STRICT AS $$
BEGIN
    IF jsonb_typeof(value) = 'string' THEN
        RETURN (value #>> '{}')::jsonb;
    END IF;
    RETURN value;
EXCEPTION WHEN invalid_text_representation OR numeric_value_out_of_range THEN
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION server_tools_eval.as_array(value jsonb)
RETURNS jsonb LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN jsonb_typeof(server_tools_eval.json_value(value)) = 'array'
                THEN server_tools_eval.json_value(value) ELSE '[]'::jsonb END
$$;

CREATE OR REPLACE FUNCTION server_tools_eval.is_uuid(value text)
RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    SELECT coalesce(value ~ '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$', false)
$$;

CREATE OR REPLACE FUNCTION server_tools_eval.uint(value text)
RETURNS integer LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN value ~ '^[0-9]{1,9}$' THEN value::integer END
$$;

CREATE OR REPLACE FUNCTION server_tools_eval.number(value text)
RETURNS numeric LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN length(value) <= 64
                     AND value ~ '^-?[0-9]+([.][0-9]+)?([eE][+-]?[0-9]{1,2})?$'
                THEN value::numeric END
$$;

CREATE OR REPLACE FUNCTION server_tools_eval.utc_time(value text)
RETURNS timestamptz LANGUAGE plpgsql STABLE STRICT AS $$
BEGIN
    IF value !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+]00:00)$' THEN
        RETURN NULL;
    END IF;
    RETURN value::timestamptz;
EXCEPTION WHEN invalid_datetime_format OR datetime_field_overflow THEN
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION server_tools_eval.valid_snapshot(body jsonb)
RETURNS boolean LANGUAGE plpgsql STABLE AS $$
DECLARE
    groups jsonb := server_tools_eval.json_value(body->'groups');
    jobs jsonb := server_tools_eval.json_value(body->'jobs');
    services jsonb := server_tools_eval.json_value(body->'services');
    j jsonb;
    s jsonb;
    k text;
    v jsonb;
    service_monitor boolean := false;
BEGIN
    IF body->>'snapshot_version' IS DISTINCT FROM '1'
       OR body->>'snapshot_status' IS DISTINCT FROM 'complete'
       OR NOT coalesce(body->>'snapshot_hash' ~ '^[0-9a-f]{64}$', false)
       OR NOT coalesce(body->>'git_commit' ~ '^[0-9a-f]{40,64}$', false)
       OR NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = body->>'cron_timezone')
       OR NOT coalesce(server_tools_eval.uint(body->>'snapshot_interval_s') BETWEEN 60 AND 604800, false)
       OR NOT coalesce(server_tools_eval.uint(body->>'snapshot_offset_s') <
                       server_tools_eval.uint(body->>'snapshot_interval_s'), false)
       OR jsonb_typeof(groups) IS DISTINCT FROM 'object'
       OR jsonb_typeof(jobs) IS DISTINCT FROM 'array'
       OR jsonb_typeof(services) IS DISTINCT FROM 'array' THEN
        RETURN false;
    END IF;
    IF jsonb_array_length(jobs) = 0 OR jsonb_array_length(services) > 64 THEN
        RETURN false;
    END IF;
    FOR k,v IN SELECT key,value FROM jsonb_each(groups) LOOP
        IF k !~ '^[A-Za-z_][A-Za-z0-9_-]*$' OR jsonb_typeof(v) <> 'boolean' THEN
            RETURN false;
        END IF;
    END LOOP;
    IF (SELECT count(DISTINCT value->>'job_id') FROM jsonb_array_elements(jobs)) <> jsonb_array_length(jobs)
       OR (SELECT count(DISTINCT value->>'name') FROM jsonb_array_elements(services)) <> jsonb_array_length(services) THEN
        RETURN false;
    END IF;
    FOR j IN SELECT value FROM jsonb_array_elements(jobs) LOOP
        IF jsonb_typeof(j) IS DISTINCT FROM 'object'
           OR NOT coalesce(j->>'job_id' ~ '^[A-Za-z0-9][A-Za-z0-9._-]*$', false)
           OR NOT coalesce(j->>'service_name' ~ '^[a-z][a-z0-9-]{0,62}$', false)
           OR NOT coalesce(groups ? (j->>'group'), false)
           OR jsonb_typeof(j->'enabled') IS DISTINCT FROM 'boolean'
           OR jsonb_typeof(j->'job_enabled') IS DISTINCT FROM 'boolean'
           OR jsonb_typeof(j->'run_telemetry') IS DISTINCT FROM 'boolean'
           OR NOT coalesce(length(j->>'schedule') BETWEEN 9 AND 256, false)
           OR server_tools_eval.uint(j->>'timeout_s') IS NULL
           OR NOT (j ?& ARRAY['interval_s','max_delay_s','offset_s','expected_duration_s'])
           OR NOT coalesce(j->>'delay_source' IN ('auto','override','legacy','unavailable'), false)
           OR (j->>'interval_s' IS NOT NULL AND
               NOT coalesce(server_tools_eval.uint(j->>'interval_s') BETWEEN 1 AND 86400, false))
           OR (j->>'expected_duration_s' IS NOT NULL AND
               (NOT coalesce(server_tools_eval.uint(j->>'expected_duration_s') > 0, false)
                OR j->'run_telemetry' <> 'true'::jsonb))
           OR (j->>'delay_source' = 'unavailable' AND
               (j->'enabled' = 'true'::jsonb OR j->>'max_delay_s' IS NOT NULL OR j->>'offset_s' IS NOT NULL))
           OR (j->>'delay_source' <> 'unavailable' AND server_tools_eval.uint(j->>'max_delay_s') IS NULL)
           OR (j->>'delay_source' = 'auto' AND
               NOT coalesce(server_tools_eval.uint(j->>'offset_s') <= server_tools_eval.uint(j->>'max_delay_s'), false))
           OR (j->>'delay_source' <> 'auto' AND j->>'offset_s' IS NOT NULL) THEN
            RETURN false;
        END IF;
        IF (j->>'enabled')::boolean IS DISTINCT FROM
           ((j->>'job_enabled')::boolean AND (groups->>(j->>'group'))::boolean) THEN
            RETURN false;
        END IF;
        IF j->>'job_id' = 'monitoring-services' AND j->'enabled' = 'true'::jsonb THEN
            service_monitor := true;
        END IF;
    END LOOP;
    IF NOT service_monitor AND jsonb_array_length(services) <> 0 THEN RETURN false; END IF;
    FOR s IN SELECT value FROM jsonb_array_elements(services) LOOP
        IF jsonb_typeof(s) IS DISTINCT FROM 'object'
           OR NOT coalesce(s->>'name' ~ '^[A-Za-z0-9_.@:\\-]+[.]service$' AND left(s->>'name',1) <> '-', false)
           OR NOT coalesce(s->>'expected' IN ('active','inactive'), false) THEN
            RETURN false;
        END IF;
    END LOOP;
    RETURN true;
END;
$$;

-- Initialize the source adapter before creating its dependent views.
SELECT server_tools_eval.refresh_sources(:'source_schema', :'source_naming');

CREATE OR REPLACE VIEW server_tools_eval.v_valid_events AS
SELECT service, event_time, device_id, event_id, body
FROM server_tools_eval.v_events
WHERE server_tools_eval.is_uuid(device_id) AND nullif(event_id, '') IS NOT NULL
  AND body->>'db_version' = '3'
  AND event_time IS NOT NULL AND event_time <= CURRENT_TIMESTAMP;

CREATE OR REPLACE VIEW server_tools_eval.v_latest_config AS
SELECT DISTINCT ON (device_id)
    device_id, event_time AS config_time, event_id, body->>'snapshot_hash' AS snapshot_hash,
    body->>'cron_timezone' AS cron_timezone, body->>'git_commit' AS git_commit,
    server_tools_eval.json_value(body->'groups') AS groups,
    server_tools_eval.json_value(body->'jobs') AS jobs,
    server_tools_eval.json_value(body->'services') AS services
FROM server_tools_eval.v_valid_events
WHERE service = 'config-snapshot' AND server_tools_eval.valid_snapshot(body)
ORDER BY device_id, event_time DESC, event_id DESC, body::text DESC;

CREATE OR REPLACE VIEW server_tools_eval.v_expected_jobs AS
SELECT c.device_id, c.config_time, c.cron_timezone,
       j->>'job_id' AS job_id, j->>'service_name' AS service_name, j->>'group' AS job_group,
       (j->>'enabled')::boolean AS enabled, (j->>'job_enabled')::boolean AS job_enabled,
       j->>'schedule' AS schedule, server_tools_eval.uint(j->>'interval_s') AS interval_s,
       server_tools_eval.uint(j->>'max_delay_s') AS max_delay_s, j->>'delay_source' AS delay_source,
       server_tools_eval.uint(j->>'offset_s') AS offset_s,
       server_tools_eval.uint(j->>'timeout_s') AS timeout_s,
       server_tools_eval.uint(j->>'expected_duration_s') AS expected_duration_s,
       (j->>'run_telemetry')::boolean AS run_telemetry
FROM server_tools_eval.v_latest_config c
CROSS JOIN LATERAL jsonb_array_elements(c.jobs) j;
