#!/usr/bin/env bash
# Runs once, as the Postgres superuser, when the data volume is first created.
# Creates two databases with separate, least-privilege roles (blueprint §10):
#
#   agenthive  owned by agenthive_app   (platform state)
#   bizdata      owned by bizdata_admin     (business data; used only by the seed job)
#                read by   bizdata_reader   (read-only; used only by the Database MCP server)
#
# No role can connect to the other database.
set -euo pipefail

: "${APP_DB_PASSWORD:?APP_DB_PASSWORD is required}"
: "${BIZDATA_ADMIN_PASSWORD:?BIZDATA_ADMIN_PASSWORD is required}"
: "${BIZDATA_READER_PASSWORD:?BIZDATA_READER_PASSWORD is required}"

# These passwords are pasted into connection URLs by docker-compose.yml, so they
# must be URL-safe. Failing here gives a clear message instead of a DNS error later.
for name in APP_DB_PASSWORD BIZDATA_ADMIN_PASSWORD BIZDATA_READER_PASSWORD; do
  if [[ ! "${!name}" =~ ^[A-Za-z0-9._~-]+$ ]]; then
    echo "ERROR: $name may only contain letters, digits and - _ . ~ (it is used inside URLs)." >&2
    exit 1
  fi
done

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v app_pw="$APP_DB_PASSWORD" \
  -v admin_pw="$BIZDATA_ADMIN_PASSWORD" \
  -v reader_pw="$BIZDATA_READER_PASSWORD" <<'SQL'
CREATE ROLE agenthive_app LOGIN PASSWORD :'app_pw';
CREATE DATABASE agenthive OWNER agenthive_app;
REVOKE ALL ON DATABASE agenthive FROM PUBLIC;
GRANT CONNECT ON DATABASE agenthive TO agenthive_app;

CREATE ROLE bizdata_admin LOGIN PASSWORD :'admin_pw';
CREATE ROLE bizdata_reader LOGIN PASSWORD :'reader_pw' CONNECTION LIMIT 20;
-- Defense in depth: even if SQL validation had a bug, this role cannot write,
-- and runaway queries are cut off server-side.
ALTER ROLE bizdata_reader SET default_transaction_read_only = on;
ALTER ROLE bizdata_reader SET statement_timeout = '10s';
ALTER ROLE bizdata_reader SET idle_in_transaction_session_timeout = '30s';

CREATE DATABASE bizdata OWNER bizdata_admin;
REVOKE ALL ON DATABASE bizdata FROM PUBLIC;
GRANT CONNECT ON DATABASE bizdata TO bizdata_admin, bizdata_reader;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname agenthive <<'SQL'
CREATE EXTENSION IF NOT EXISTS citext;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO agenthive_app;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname bizdata <<'SQL'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO bizdata_admin;
GRANT CREATE ON DATABASE bizdata TO bizdata_admin;
SQL
