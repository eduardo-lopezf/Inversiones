#!/bin/sh
# Crea la base y los cuatro roles de data-model.md. Lo ejecuta PostgreSQL una sola vez, al inicializarse.
set -eu
secret() { cat "/run/secrets/$1"; }

psql -v ON_ERROR_STOP=1 -U postgres \
  -v app_pw="$(secret db_app)" -v migrator_pw="$(secret db_migrator)" -v backup_pw="$(secret db_backup)" <<'SQL'
CREATE ROLE migrator LOGIN PASSWORD :'migrator_pw';
CREATE ROLE app LOGIN PASSWORD :'app_pw';
CREATE ROLE backup LOGIN BYPASSRLS PASSWORD :'backup_pw';
CREATE ROLE identity_resolver NOLOGIN BYPASSRLS;
-- Necesario para entregar a identity_resolver la propiedad de sus funciones
GRANT identity_resolver TO migrator WITH INHERIT FALSE, SET TRUE;

CREATE DATABASE inversiones OWNER migrator;
REVOKE ALL ON DATABASE inversiones FROM PUBLIC;
GRANT CONNECT ON DATABASE inversiones TO app, backup;
\connect inversiones
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO app, backup, identity_resolver;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public GRANT SELECT ON TABLES TO backup;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public GRANT SELECT ON SEQUENCES TO backup;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
SQL
