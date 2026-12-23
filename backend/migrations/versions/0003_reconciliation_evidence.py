"""Evidencias, su enlace con los movimientos y conciliaciones contra la institución."""

from alembic import op

revision = "0003"
down_revision = "0002"

SQL = """
CREATE TABLE evidence (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace,
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    media_type text NOT NULL CHECK (media_type IN ('image/png', 'image/jpeg', 'application/pdf')),
    size_bytes integer NOT NULL CHECK (size_bytes BETWEEN 1 AND 10485760),
    original_name text NOT NULL CHECK (length(original_name) BETWEEN 1 AND 120),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, workspace_id),
    UNIQUE (workspace_id, sha256)
);
GRANT SELECT, INSERT ON evidence TO app;

CREATE TABLE transaction_evidence (
    transaction_id uuid NOT NULL,
    evidence_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    PRIMARY KEY (transaction_id, evidence_id),
    FOREIGN KEY (transaction_id, workspace_id) REFERENCES transaction (id, workspace_id),
    FOREIGN KEY (evidence_id, workspace_id) REFERENCES evidence (id, workspace_id)
);
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON transaction_evidence
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();
GRANT SELECT, INSERT ON transaction_evidence TO app;

CREATE TABLE reconciliation (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    as_of date NOT NULL,
    status text NOT NULL CHECK (status IN ('balanced', 'differences', 'needs_review')),
    observed_at timestamptz NOT NULL DEFAULT now(),
    evidence_id uuid,
    UNIQUE (id, workspace_id),
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id),
    FOREIGN KEY (evidence_id, workspace_id) REFERENCES evidence (id, workspace_id)
);
CREATE INDEX ON reconciliation (account_id, as_of DESC, observed_at DESC);
GRANT SELECT, INSERT, UPDATE (status) ON reconciliation TO app;

CREATE TABLE reconciliation_item (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    reconciliation_id uuid NOT NULL,
    position smallint NOT NULL,
    kind text NOT NULL CHECK (kind IN ('SECURITY', 'CASH_TOTAL', 'CASH_AVAILABLE')),
    listing_id uuid REFERENCES listing,
    currency text CHECK (currency IN ('MXN', 'USD')),
    observed numeric(28, 10),
    calculated numeric(28, 10) NOT NULL,
    difference numeric(28, 10) NOT NULL,
    UNIQUE NULLS NOT DISTINCT (reconciliation_id, kind, listing_id, currency),
    FOREIGN KEY (reconciliation_id, workspace_id) REFERENCES reconciliation (id, workspace_id),
    CHECK ((kind = 'SECURITY') = (listing_id IS NOT NULL) AND (kind = 'SECURITY') = (currency IS NULL)),
    -- Lo no capturado cuenta como cero al comparar
    CHECK (difference = coalesce(observed, 0) - calculated)
);
-- Lo que el usuario vio no se modifica: solo cambia lo calculado
GRANT SELECT, INSERT, DELETE, UPDATE (calculated, difference) ON reconciliation_item TO app;

DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['evidence', 'transaction_evidence', 'reconciliation', 'reconciliation_item'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY own ON %I USING (workspace_id = current_workspace())
                        WITH CHECK (workspace_id = current_workspace())', t);
    END LOOP;
END $$;
CREATE POLICY visible_listing ON reconciliation_item AS RESTRICTIVE FOR INSERT WITH CHECK (
    listing_id IS NULL OR EXISTS (SELECT 1 FROM listing l WHERE l.id = listing_id)
);
CREATE POLICY only_uncaptured ON reconciliation_item AS RESTRICTIVE FOR DELETE USING (observed IS NULL);
"""


def upgrade():
    # Directo al controlador: varias sentencias, sin interpretar % ni :
    op.get_bind().connection.driver_connection.execute(SQL)
