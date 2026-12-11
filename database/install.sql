\set ON_ERROR_STOP on
-- Run explicitly as an operator with CREATE permission in the target database.
-- Required: -v source_schema=telemetry -v source_naming=hyphen (or underscore).
BEGIN;
CREATE SCHEMA IF NOT EXISTS server_tools_eval;
\ir sources.sql
\ir status.sql
\ir counters.sql
\ir job-expectations.sql
\ir incidents.sql
\ir proxmox.sql
COMMIT;
