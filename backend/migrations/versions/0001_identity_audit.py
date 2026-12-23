"""Identidad, auditoría, funciones acotadas y Row-Level Security."""

from alembic import op

revision = "0001"
down_revision = None

SQL = """
CREATE FUNCTION current_workspace() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.workspace_id', true), '')::uuid $$;
GRANT EXECUTE ON FUNCTION current_workspace() TO app, identity_resolver;

CREATE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'La tabla % solo admite inserción', TG_TABLE_NAME; END $$;

-- "user" no pertenece a un espacio: la API no tiene permiso sobre ella
CREATE TABLE "user" (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE workspace (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    base_currency text NOT NULL DEFAULT 'MXN' CHECK (base_currency IN ('MXN', 'USD')),
    timezone text NOT NULL DEFAULT 'America/Mexico_City',
    tax_country text NOT NULL DEFAULT 'MX' CHECK (tax_country ~ '^[A-Z]{2}$')
);
ALTER TABLE workspace ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON workspace USING (id = current_workspace()) WITH CHECK (id = current_workspace());
GRANT SELECT ON workspace TO app;

CREATE TABLE membership (
    user_id uuid NOT NULL REFERENCES "user",
    workspace_id uuid NOT NULL REFERENCES workspace,
    role text NOT NULL DEFAULT 'owner' CHECK (role = 'owner'),
    PRIMARY KEY (user_id, workspace_id)
);
GRANT SELECT ON membership TO app;

CREATE TABLE session (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    token_hash text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    FOREIGN KEY (user_id, workspace_id) REFERENCES membership (user_id, workspace_id)
);
GRANT SELECT, INSERT, UPDATE (revoked_at) ON session TO app;

DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['membership', 'session'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY own ON %I USING (workspace_id = current_workspace())
                        WITH CHECK (workspace_id = current_workspace())', t);
    END LOOP;
END $$;

CREATE TABLE audit_event (
    id uuid PRIMARY KEY,
    workspace_id uuid REFERENCES workspace,
    actor_type text NOT NULL CHECK (actor_type IN ('user', 'api_token', 'system')),
    actor_id uuid,
    action text NOT NULL,
    target uuid,
    outcome text NOT NULL CHECK (outcome IN ('ok', 'denied')),
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON audit_event (workspace_id, occurred_at DESC);
ALTER TABLE audit_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_event FORCE ROW LEVEL SECURITY;
CREATE POLICY own_read ON audit_event FOR SELECT USING (workspace_id = current_workspace());
CREATE POLICY own_insert ON audit_event FOR INSERT WITH CHECK (
    workspace_id = current_workspace()
    -- Acceso fallido: no hay espacio ni identidad, y nadie puede leerlo desde la API
    OR (workspace_id IS NULL AND current_workspace() IS NULL AND actor_type = 'system' AND actor_id IS NULL)
);
GRANT SELECT, INSERT ON audit_event TO app;
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_event
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();

-- Única lectura permitida antes de conocer el espacio
CREATE FUNCTION find_login(p_email text)
RETURNS TABLE (user_id uuid, password_hash text, workspace_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT u.id, u.password_hash, m.workspace_id
    FROM public."user" u JOIN public.membership m ON m.user_id = u.id
    WHERE u.email = p_email AND u.is_active
    ORDER BY m.workspace_id LIMIT 1
$$;

CREATE FUNCTION resolve_session(p_token_hash text)
RETURNS TABLE (session_id uuid, user_id uuid, workspace_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT s.id, s.user_id, s.workspace_id
    FROM public.session s JOIN public."user" u ON u.id = s.user_id
    WHERE s.token_hash = p_token_hash AND s.revoked_at IS NULL AND s.expires_at > now() AND u.is_active
$$;

GRANT SELECT ON "user", membership, session TO identity_resolver;
GRANT CREATE ON SCHEMA public TO identity_resolver;
ALTER FUNCTION find_login(text) OWNER TO identity_resolver;
ALTER FUNCTION resolve_session(text) OWNER TO identity_resolver;
REVOKE CREATE ON SCHEMA public FROM identity_resolver;
SET LOCAL ROLE identity_resolver;
REVOKE ALL ON FUNCTION find_login(text), resolve_session(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION find_login(text), resolve_session(text) TO app;
RESET ROLE;
"""


def upgrade():
    # Directo al controlador: varias sentencias, sin interpretar % ni :
    op.get_bind().connection.driver_connection.execute(SQL)
