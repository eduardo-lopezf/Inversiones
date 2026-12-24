"""Renta fija: contratos, sus condiciones, tasas de retención, constancias y su partida en el libro."""

from alembic import op

revision = "0006"
down_revision = "0005"

SQL = """
INSERT INTO institution VALUES (gen_random_uuid(), 'BIM', 'BIM', 'MX');

CREATE TABLE withholding_rate (
    id uuid PRIMARY KEY,
    workspace_id uuid REFERENCES workspace,
    country text NOT NULL CHECK (country ~ '^[A-Z]{2}$'),
    year smallint NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    rate numeric(28, 10) NOT NULL CHECK (rate BETWEEN 0 AND 1),
    source text NOT NULL CHECK (length(source) BETWEEN 1 AND 200),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX ON withholding_rate (country, year);
-- Tasa anual sobre el capital, verificada en la Ley de Ingresos de cada año
INSERT INTO withholding_rate (id, country, year, rate, source) VALUES
    (gen_random_uuid(), 'MX', 2026, 0.0090, 'https://www.diputados.gob.mx/LeyesBiblio/pdf/LIF_2026.pdf'),
    (gen_random_uuid(), 'MX', 2027, 0.0068, 'https://www.diputados.gob.mx/LeyesBiblio/pdf/LIF_2027.pdf');
ALTER TABLE withholding_rate ENABLE ROW LEVEL SECURITY;
ALTER TABLE withholding_rate FORCE ROW LEVEL SECURITY;
CREATE POLICY visible ON withholding_rate FOR SELECT USING (
    workspace_id = current_workspace() OR (workspace_id IS NULL AND current_workspace() IS NOT NULL)
);
CREATE POLICY own_insert ON withholding_rate FOR INSERT WITH CHECK (workspace_id = current_workspace());

CREATE TABLE contract (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    product text NOT NULL CHECK (product IN ('PRLV', 'CEDE')),
    currency text NOT NULL CHECK (currency = 'MXN'),
    UNIQUE (id, workspace_id),
    UNIQUE (id, account_id, workspace_id),
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id)
);
CREATE INDEX ON contract (account_id);

CREATE TABLE contract_terms (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    alias text NOT NULL CHECK (length(alias) BETWEEN 1 AND 60),
    last4 text CHECK (last4 ~ '^[A-Za-z0-9]{4}$'),
    annual_rate numeric(28, 10) NOT NULL CHECK (annual_rate > 0 AND annual_rate <= 1),
    start_date date NOT NULL,
    payment_dates date[] NOT NULL CHECK (cardinality(payment_dates) BETWEEN 1 AND 120),
    interest_basis smallint NOT NULL CHECK (interest_basis IN (360, 365)),
    withholding_basis smallint NOT NULL CHECK (withholding_basis IN (360, 365)),
    reason text CHECK (length(reason) BETWEEN 3 AND 500),
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (contract_id, workspace_id) REFERENCES contract (id, workspace_id),
    CHECK (payment_dates[1] > start_date AND array_position(payment_dates, NULL) IS NULL)
);
CREATE INDEX ON contract_terms (contract_id, recorded_at DESC);

CREATE TABLE tax_certificate (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    year smallint NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    currency text NOT NULL CHECK (currency = 'MXN'),
    nominal_interest numeric(28, 10) NOT NULL CHECK (nominal_interest >= 0),
    withholding numeric(28, 10) NOT NULL CHECK (withholding >= 0),
    evidence_id uuid,
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id),
    FOREIGN KEY (evidence_id, workspace_id) REFERENCES evidence (id, workspace_id)
);
CREATE INDEX ON tax_certificate (account_id, year, recorded_at DESC);

DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['contract', 'contract_terms', 'tax_certificate'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY own ON %I USING (workspace_id = current_workspace())
                        WITH CHECK (workspace_id = current_workspace())', t);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['withholding_rate', 'contract', 'contract_terms', 'tax_certificate'] LOOP
        EXECUTE format('GRANT SELECT, INSERT ON %I TO app', t);
        EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON %I
                        FOR EACH STATEMENT EXECUTE FUNCTION forbid_change()', t);
    END LOOP;
END $$;

ALTER TABLE transaction
    ADD COLUMN contract_id uuid,
    ADD COLUMN scheduled_date date,
    DROP CONSTRAINT transaction_type_check,
    ADD CONSTRAINT transaction_type_check CHECK (type IN (
        'OPENING', 'BUY', 'SELL', 'DIVIDEND', 'FEE', 'TAX', 'DEPOSIT', 'WITHDRAWAL', 'FX_CONVERSION', 'SPLIT',
        'PLACEMENT', 'INTEREST', 'REDEMPTION', 'REVERSAL')),
    -- Un contrato y sus movimientos siempre comparten cuenta
    ADD FOREIGN KEY (contract_id, account_id, workspace_id) REFERENCES contract (id, account_id, workspace_id),
    ADD CONSTRAINT transaction_contract_check CHECK (CASE
        WHEN type IN ('PLACEMENT', 'INTEREST', 'REDEMPTION') THEN contract_id IS NOT NULL
        WHEN type IN ('OPENING', 'REVERSAL') THEN true
        ELSE contract_id IS NULL END),
    ADD CONSTRAINT transaction_scheduled_check CHECK (
        scheduled_date IS NULL OR (contract_id IS NOT NULL AND type IN ('INTEREST', 'REDEMPTION', 'REVERSAL')));
CREATE INDEX ON transaction (contract_id) WHERE contract_id IS NOT NULL;

-- La forma de una partida de contrato ya la exige transaction_leg_check: moneda e importe, sin títulos
ALTER TABLE transaction_leg
    DROP CONSTRAINT transaction_leg_kind_check,
    ADD CONSTRAINT transaction_leg_kind_check CHECK (kind IN ('SECURITY', 'CASH', 'CONTRACT'));

ALTER TABLE transaction_draft
    ADD COLUMN contract_id uuid,
    ADD FOREIGN KEY (contract_id, account_id, workspace_id) REFERENCES contract (id, account_id, workspace_id),
    DROP CONSTRAINT transaction_draft_check,
    ADD CONSTRAINT transaction_draft_check CHECK (CASE status
        WHEN 'confirmed' THEN num_nonnulls(transaction_id, contract_id) > 0
        ELSE transaction_id IS NULL END);
GRANT UPDATE (contract_id) ON transaction_draft TO app;

ALTER TABLE reconciliation_item
    ADD COLUMN contract_id uuid,
    ADD COLUMN reference text CHECK (length(reference) BETWEEN 1 AND 60),
    ADD FOREIGN KEY (contract_id, workspace_id) REFERENCES contract (id, workspace_id),
    DROP CONSTRAINT reconciliation_item_kind_check,
    DROP CONSTRAINT reconciliation_item_check,
    DROP CONSTRAINT reconciliation_item_reconciliation_id_kind_listing_id_curre_key,
    ADD CONSTRAINT reconciliation_item_kind_check CHECK (
        kind IN ('SECURITY', 'CASH_TOTAL', 'CASH_AVAILABLE', 'CONTRACT', 'CONTRACT_UNKNOWN')),
    ADD CONSTRAINT reconciliation_item_check CHECK (
        (kind = 'SECURITY') = (listing_id IS NOT NULL) AND (kind = 'SECURITY') = (currency IS NULL)
        AND (kind = 'CONTRACT') = (contract_id IS NOT NULL) AND (kind = 'CONTRACT_UNKNOWN') = (reference IS NOT NULL)),
    ADD CONSTRAINT reconciliation_item_once UNIQUE NULLS NOT DISTINCT
        (reconciliation_id, kind, listing_id, currency, contract_id, reference);
"""


def upgrade():
    # Directo al controlador: varias sentencias, sin interpretar % ni :
    op.get_bind().connection.driver_connection.execute(SQL)
