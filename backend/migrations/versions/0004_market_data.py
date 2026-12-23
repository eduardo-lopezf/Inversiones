"""Precios y tipos de cambio. Solo se agregan: una corrección es un registro nuevo."""

from alembic import op

revision = "0004"
down_revision = "0003"

SQL = """
CREATE TABLE price (
    id uuid PRIMARY KEY,
    workspace_id uuid REFERENCES workspace,
    listing_id uuid NOT NULL REFERENCES listing,
    price_date date NOT NULL,
    value numeric(28, 10) NOT NULL CHECK (value > 0),
    currency text NOT NULL CHECK (currency IN ('MXN', 'USD')),
    source text NOT NULL CHECK (length(source) BETWEEN 1 AND 60),
    kind text NOT NULL CHECK (kind IN ('close', 'manual')),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX ON price (listing_id, price_date DESC);

CREATE TABLE fx_rate (
    id uuid PRIMARY KEY,
    workspace_id uuid REFERENCES workspace,
    base text NOT NULL DEFAULT 'USD' CHECK (base = 'USD'),
    quote text NOT NULL DEFAULT 'MXN' CHECK (quote = 'MXN'),
    rate_date date NOT NULL,
    rate numeric(28, 10) NOT NULL CHECK (rate > 0),
    source text NOT NULL CHECK (length(source) BETWEEN 1 AND 60),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX ON fx_rate (workspace_id, rate_date DESC);

DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['price', 'fx_rate'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY visible ON %I FOR SELECT
            USING (workspace_id = current_workspace()
                   OR (workspace_id IS NULL AND current_workspace() IS NOT NULL))', t);
        EXECUTE format('GRANT SELECT, INSERT ON %I TO app', t);
    END LOOP;
END $$;
-- El listado debe ser visible y tener la misma moneda
CREATE POLICY own_insert ON price FOR INSERT WITH CHECK (
    workspace_id = current_workspace()
    AND EXISTS (SELECT 1 FROM listing l WHERE l.id = listing_id AND l.currency = price.currency)
);
CREATE POLICY own_insert ON fx_rate FOR INSERT WITH CHECK (workspace_id = current_workspace());
"""


def upgrade():
    # Directo al controlador: varias sentencias, sin interpretar % ni :
    op.get_bind().connection.driver_connection.execute(SQL)
