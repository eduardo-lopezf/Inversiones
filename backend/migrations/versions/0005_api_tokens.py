"""Tokens de solo lectura para el MCP."""

from alembic import op

revision = "0005"
down_revision = "0004"

SQL = """
CREATE TABLE api_token (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    scope text NOT NULL DEFAULT 'read' CHECK (scope = 'read'),
    token_hash text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    last_used_at timestamptz,
    FOREIGN KEY (user_id, workspace_id) REFERENCES membership (user_id, workspace_id)
);
GRANT SELECT, INSERT, UPDATE (revoked_at, last_used_at) ON api_token TO app;
ALTER TABLE api_token ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_token FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON api_token USING (workspace_id = current_workspace())
    WITH CHECK (workspace_id = current_workspace());

CREATE FUNCTION resolve_api_token(p_token_hash text)
RETURNS TABLE (token_id uuid, user_id uuid, workspace_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT t.id, t.user_id, t.workspace_id
    FROM public.api_token t JOIN public."user" u ON u.id = t.user_id
    WHERE t.token_hash = p_token_hash AND t.revoked_at IS NULL AND t.expires_at > now() AND u.is_active
$$;
GRANT SELECT ON api_token TO identity_resolver;
GRANT CREATE ON SCHEMA public TO identity_resolver;
ALTER FUNCTION resolve_api_token(text) OWNER TO identity_resolver;
REVOKE CREATE ON SCHEMA public FROM identity_resolver;
SET LOCAL ROLE identity_resolver;
REVOKE ALL ON FUNCTION resolve_api_token(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION resolve_api_token(text) TO app;
RESET ROLE;
"""


def upgrade():
    # Directo al controlador: varias sentencias, sin interpretar % ni :
    op.get_bind().connection.driver_connection.execute(SQL)
