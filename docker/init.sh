#!/bin/bash
set -e
pg_restore --username postgres --dbname website --no-owner --no-acl \
  --exit-on-error --single-transaction /website.dump
psql --username postgres --dbname website --set ON_ERROR_STOP=1 <<'SQL'
CREATE ROLE viewer LOGIN PASSWORD 'local-reader';
GRANT USAGE ON SCHEMA public TO viewer;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO viewer;
ALTER ROLE viewer SET default_transaction_read_only = on;
ANALYZE;
SQL
