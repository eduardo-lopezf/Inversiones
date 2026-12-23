"""Catálogo, cuentas, libro contable de solo inserción y borradores."""

from alembic import op

revision = "0002"
down_revision = "0001"

SQL = """
CREATE TABLE institution (
    id uuid PRIMARY KEY,
    code text NOT NULL UNIQUE,
    name text NOT NULL,
    country text NOT NULL
);
INSERT INTO institution VALUES (gen_random_uuid(), 'BANAMEX', 'Banamex', 'MX');
GRANT SELECT ON institution TO app;

CREATE TABLE instrument (
    id uuid PRIMARY KEY,
    workspace_id uuid REFERENCES workspace,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    type text NOT NULL DEFAULT 'ETF' CHECK (type = 'ETF'),
    isin text CHECK (isin ~ '^[A-Z]{2}[A-Z0-9]{9}[0-9]$'),
    UNIQUE (workspace_id, isin)
);

CREATE TABLE listing (
    id uuid PRIMARY KEY,
    workspace_id uuid REFERENCES workspace,
    instrument_id uuid NOT NULL REFERENCES instrument,
    market text NOT NULL CHECK (market IN ('SIC', 'BMV', 'US')),
    ticker text NOT NULL CHECK (ticker = upper(ticker) AND ticker <> ''),
    currency text NOT NULL CHECK (currency IN ('MXN', 'USD')),
    UNIQUE NULLS NOT DISTINCT (workspace_id, market, ticker)
);
CREATE INDEX ON listing (instrument_id);

DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['instrument', 'listing'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY visible ON %I FOR SELECT
            USING (workspace_id = current_workspace()
                   OR (workspace_id IS NULL AND current_workspace() IS NOT NULL))', t);
        EXECUTE format('GRANT SELECT, INSERT ON %I TO app', t);
    END LOOP;
END $$;
CREATE POLICY own_insert ON instrument FOR INSERT WITH CHECK (workspace_id = current_workspace());
-- La llave foránea no aplica RLS: la política exige que el ETF sea visible
CREATE POLICY own_insert ON listing FOR INSERT WITH CHECK (
    workspace_id = current_workspace() AND EXISTS (SELECT 1 FROM instrument i WHERE i.id = instrument_id)
);

CREATE TABLE account (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace,
    institution_id uuid NOT NULL REFERENCES institution,
    alias text NOT NULL CHECK (length(alias) BETWEEN 1 AND 60),
    last4 text CHECK (last4 ~ '^[0-9]{4}$'),
    opened_on date,
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'closed')),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, alias)
);
GRANT SELECT, INSERT ON account TO app;

CREATE TABLE transaction (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    type text NOT NULL CHECK (type IN ('OPENING', 'BUY', 'SELL', 'DIVIDEND', 'FEE', 'TAX', 'DEPOSIT',
                                       'WITHDRAWAL', 'FX_CONVERSION', 'SPLIT', 'REVERSAL')),
    trade_date date NOT NULL,
    settlement_date date NOT NULL,
    sequence bigint NOT NULL GENERATED ALWAYS AS IDENTITY UNIQUE,
    fx_to_base numeric(28, 10) CHECK (fx_to_base > 0),
    fx_date date,
    fx_source text CHECK (fx_source <> ''),
    split_from numeric(28, 10) CHECK (split_from > 0),
    split_to numeric(28, 10) CHECK (split_to > 0),
    reverses_id uuid UNIQUE,
    replaces_id uuid UNIQUE,
    source text NOT NULL CHECK (source = 'manual'),
    source_ref text CHECK (source_ref IS NULL),
    connector_version text CHECK (connector_version IS NULL),
    note text CHECK (length(note) <= 500),
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, workspace_id),
    UNIQUE (id, account_id, workspace_id),
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id),
    -- Una corrección siempre permanece en la misma cuenta
    FOREIGN KEY (reverses_id, account_id, workspace_id) REFERENCES transaction (id, account_id, workspace_id),
    FOREIGN KEY (replaces_id, account_id, workspace_id) REFERENCES transaction (id, account_id, workspace_id),
    CHECK (settlement_date >= trade_date),
    CHECK (num_nulls(fx_to_base, fx_date, fx_source) IN (0, 3)),
    CHECK ((type = 'SPLIT') = (split_from IS NOT NULL) AND (type = 'SPLIT') = (split_to IS NOT NULL)),
    CHECK ((type = 'REVERSAL') = (reverses_id IS NOT NULL))
);
CREATE INDEX ON transaction (workspace_id, trade_date DESC, sequence DESC);
CREATE INDEX ON transaction (account_id);

CREATE TABLE transaction_leg (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    transaction_id uuid NOT NULL,
    position smallint NOT NULL,
    kind text NOT NULL CHECK (kind IN ('SECURITY', 'CASH')),
    category text NOT NULL CHECK (category IN ('principal', 'fee', 'vat', 'withholding', 'income', 'transfer',
                                               'conversion', 'opening', 'split')),
    listing_id uuid REFERENCES listing,
    quantity numeric(28, 10),
    currency text CHECK (currency IN ('MXN', 'USD')),
    amount numeric(28, 10),
    cost_amount numeric(28, 10),
    UNIQUE (transaction_id, position),
    FOREIGN KEY (transaction_id, workspace_id) REFERENCES transaction (id, workspace_id),
    CHECK (CASE kind
        WHEN 'SECURITY' THEN num_nulls(listing_id, quantity) = 0 AND num_nonnulls(currency, amount) = 0
        ELSE num_nulls(currency, amount) = 0 AND num_nonnulls(listing_id, quantity, cost_amount) = 0 END),
    CHECK (cost_amount IS NULL OR category = 'opening')
);
CREATE INDEX ON transaction_leg (listing_id);

CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON transaction
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON transaction_leg
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();
GRANT SELECT, INSERT ON transaction, transaction_leg TO app;

CREATE TABLE transaction_draft (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    payload jsonb NOT NULL,
    effect jsonb NOT NULL,
    warnings jsonb NOT NULL,
    possible_duplicates uuid[] NOT NULL,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'discarded', 'expired')),
    transaction_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id),
    FOREIGN KEY (transaction_id, workspace_id) REFERENCES transaction (id, workspace_id),
    CHECK ((status = 'confirmed') = (transaction_id IS NOT NULL))
);
GRANT SELECT, INSERT, UPDATE (status, transaction_id) ON transaction_draft TO app;

DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['account', 'transaction', 'transaction_draft'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY own ON %I USING (workspace_id = current_workspace())
                        WITH CHECK (workspace_id = current_workspace())', t);
    END LOOP;
END $$;
ALTER TABLE transaction_leg ENABLE ROW LEVEL SECURITY;
ALTER TABLE transaction_leg FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON transaction_leg USING (workspace_id = current_workspace()) WITH CHECK (
    workspace_id = current_workspace()
    AND (listing_id IS NULL OR EXISTS (SELECT 1 FROM listing l WHERE l.id = listing_id))
);
"""


def upgrade():
    # Directo al controlador: varias sentencias, sin interpretar % ni :
    op.get_bind().connection.driver_connection.execute(SQL)
