"""Órdenes supervisadas: segundo factor, límites, reglas, órdenes y su ligadura con el libro."""

from alembic import op

revision = "0007"
down_revision = "0006"

SQL = """
CREATE TABLE second_factor (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    nonce bytea NOT NULL CHECK (length(nonce) = 32),
    key_id text NOT NULL,
    status text NOT NULL CHECK (status IN ('pending', 'active', 'replaced')),
    last_step bigint NOT NULL DEFAULT 0,
    failures smallint NOT NULL DEFAULT 0 CHECK (failures BETWEEN 0 AND 5),
    locked_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    activated_at timestamptz,
    UNIQUE (id, workspace_id),
    FOREIGN KEY (user_id, workspace_id) REFERENCES membership (user_id, workspace_id)
);
CREATE UNIQUE INDEX ON second_factor (workspace_id, user_id, status) WHERE status <> 'replaced';

CREATE FUNCTION second_factor_only_advances() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
    IF NEW.last_step < OLD.last_step OR (OLD.status = 'replaced' AND NEW.status <> 'replaced')
        OR (OLD.status = 'active' AND NEW.status = 'pending') THEN
        RAISE EXCEPTION 'Un segundo factor usado o reemplazado no puede volver atrás';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER only_advances BEFORE UPDATE ON second_factor
    FOR EACH ROW EXECUTE FUNCTION second_factor_only_advances();

CREATE TABLE recovery_code (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    second_factor_id uuid NOT NULL,
    code_hash text NOT NULL CHECK (code_hash ~ '^[0-9a-f]{64}$'),
    used_at timestamptz,
    UNIQUE (second_factor_id, code_hash),
    FOREIGN KEY (second_factor_id, workspace_id) REFERENCES second_factor (id, workspace_id)
);

CREATE TABLE trading_control (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace,
    kind text NOT NULL CHECK (kind IN ('PAUSE', 'RESUME', 'ENABLE_REAL', 'PRACTICE_RESET')),
    -- Nulo si lo registró una restauración o un comando local
    recorded_by uuid REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX ON trading_control (workspace_id, recorded_at DESC);

CREATE TABLE trading_limits (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace,
    max_order_mxn numeric(28, 10) NOT NULL CHECK (max_order_mxn > 0 AND max_order_mxn = round(max_order_mxn, 2)),
    max_month_mxn numeric(28, 10) NOT NULL CHECK (max_month_mxn = round(max_month_mxn, 2)),
    max_price_age_days smallint NOT NULL CHECK (max_price_age_days BETWEEN 0 AND 7),
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, workspace_id),
    CHECK (max_month_mxn >= max_order_mxn)
);
CREATE INDEX ON trading_limits (workspace_id, recorded_at DESC);

CREATE TABLE trading_limits_listing (
    limits_id uuid NOT NULL,
    listing_id uuid NOT NULL REFERENCES listing,
    workspace_id uuid NOT NULL,
    PRIMARY KEY (limits_id, listing_id),
    FOREIGN KEY (limits_id, workspace_id) REFERENCES trading_limits (id, workspace_id)
);

CREATE TABLE trading_fees (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    commission_rate numeric(28, 10) NOT NULL CHECK (commission_rate BETWEEN 0 AND 0.05),
    vat_rate numeric(28, 10) NOT NULL CHECK (vat_rate BETWEEN 0 AND 1),
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id)
);
CREATE INDEX ON trading_fees (account_id, recorded_at DESC);

CREATE TABLE sale_tax_rate (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace,
    listing_id uuid NOT NULL REFERENCES listing,
    country text NOT NULL CHECK (country ~ '^[A-Z]{2}$'),
    rate numeric(28, 10) NOT NULL CHECK (rate BETWEEN 0 AND 1),
    valid_from date NOT NULL,
    source text NOT NULL CHECK (length(source) BETWEEN 1 AND 200),
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX ON sale_tax_rate (listing_id, valid_from DESC, recorded_at DESC);

CREATE TABLE investment_rules (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    currency text NOT NULL CHECK (currency IN ('MXN', 'USD')),
    tolerance numeric(28, 10) NOT NULL CHECK (tolerance > 0 AND tolerance <= 50),
    allow_sells boolean NOT NULL DEFAULT false,
    contribution_amount numeric(28, 10)
        CHECK (contribution_amount > 0 AND contribution_amount = round(contribution_amount, 2)),
    contribution_days smallint[] NOT NULL DEFAULT '{}'
        CHECK (cardinality(contribution_days) <= 4 AND 1 <= ALL (contribution_days) AND 28 >= ALL (contribution_days)),
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id),
    CHECK (cardinality(contribution_days) = 0 OR contribution_amount IS NOT NULL)
);
CREATE INDEX ON investment_rules (account_id, recorded_at DESC);

CREATE TABLE investment_target (
    rules_id uuid NOT NULL,
    instrument_id uuid NOT NULL REFERENCES instrument,
    listing_id uuid NOT NULL REFERENCES listing,
    workspace_id uuid NOT NULL,
    weight numeric(28, 10) NOT NULL CHECK (weight > 0 AND weight <= 100),
    PRIMARY KEY (rules_id, instrument_id),
    FOREIGN KEY (rules_id, workspace_id) REFERENCES investment_rules (id, workspace_id)
);

CREATE TABLE order_proposal (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('CONTRIBUTION', 'REBALANCE')),
    mode text NOT NULL CHECK (mode IN ('real', 'practice')),
    rules_id uuid NOT NULL,
    account_id uuid NOT NULL,
    amount numeric(28, 10) CHECK (amount > 0),
    result jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (rules_id, workspace_id) REFERENCES investment_rules (id, workspace_id),
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id),
    CHECK ((kind = 'CONTRIBUTION') = (amount IS NOT NULL))
);
CREATE INDEX ON order_proposal (account_id, recorded_at DESC);

CREATE TABLE trade_order (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspace,
    mode text NOT NULL CHECK (mode IN ('real', 'practice')),
    proposal_id uuid,
    actor_type text NOT NULL CHECK (actor_type IN ('user', 'api_token')),
    actor_id uuid NOT NULL,
    rationale text CHECK (length(rationale) <= 500),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, workspace_id),
    FOREIGN KEY (proposal_id, workspace_id) REFERENCES order_proposal (id, workspace_id)
);
CREATE INDEX ON trade_order (workspace_id, recorded_at DESC);

CREATE TABLE trading_request (
    workspace_id uuid NOT NULL REFERENCES workspace,
    request_id text NOT NULL CHECK (length(request_id) BETWEEN 8 AND 80),
    request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
    order_id uuid,
    proposal_id uuid,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (workspace_id, request_id),
    FOREIGN KEY (order_id, workspace_id) REFERENCES trade_order (id, workspace_id),
    FOREIGN KEY (proposal_id, workspace_id) REFERENCES order_proposal (id, workspace_id),
    CHECK (num_nonnulls(order_id, proposal_id) = 1)
);

CREATE TABLE order_terms (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    order_id uuid NOT NULL,
    account_id uuid NOT NULL,
    listing_id uuid NOT NULL REFERENCES listing,
    side text NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity numeric(28, 10) NOT NULL CHECK (quantity > 0 AND quantity = trunc(quantity)),
    limit_price numeric(28, 10) NOT NULL CHECK (limit_price > 0 AND limit_price = round(limit_price, 4)),
    currency text NOT NULL CHECK (currency IN ('MXN', 'USD')),
    commission_rate numeric(28, 10) NOT NULL CHECK (commission_rate BETWEEN 0 AND 0.05),
    vat_rate numeric(28, 10) NOT NULL CHECK (vat_rate BETWEEN 0 AND 1),
    fx_to_base numeric(28, 10) CHECK (fx_to_base > 0),
    fx_date date,
    fx_source text,
    valid_until date NOT NULL,
    recorded_by_type text NOT NULL CHECK (recorded_by_type IN ('user', 'api_token')),
    recorded_by uuid NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, order_id, workspace_id),
    FOREIGN KEY (order_id, workspace_id) REFERENCES trade_order (id, workspace_id),
    FOREIGN KEY (account_id, workspace_id) REFERENCES account (id, workspace_id),
    CHECK (num_nonnulls(fx_to_base, fx_date, fx_source) = CASE currency WHEN 'USD' THEN 3 ELSE 0 END)
);
CREATE INDEX ON order_terms (order_id, recorded_at DESC);

CREATE TABLE order_approval (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    order_id uuid NOT NULL,
    terms_id uuid NOT NULL,
    approved_by uuid NOT NULL REFERENCES "user",
    approved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    second_factor_id uuid NOT NULL,
    totp_step bigint NOT NULL,
    -- Un código aprueba una sola orden
    UNIQUE (second_factor_id, totp_step),
    FOREIGN KEY (terms_id, order_id, workspace_id) REFERENCES order_terms (id, order_id, workspace_id),
    FOREIGN KEY (second_factor_id, workspace_id) REFERENCES second_factor (id, workspace_id)
);
CREATE INDEX ON order_approval (order_id);

CREATE TABLE order_event (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    order_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('CAPTURED', 'CLOSED')),
    outcome text CHECK (outcome IN ('cancelled', 'rejected', 'expired')),
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (order_id, kind),
    FOREIGN KEY (order_id, workspace_id) REFERENCES trade_order (id, workspace_id),
    CHECK ((kind = 'CLOSED') = (outcome IS NOT NULL))
);

CREATE TABLE practice_fill (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    order_id uuid NOT NULL,
    quantity numeric(28, 10) NOT NULL CHECK (quantity > 0 AND quantity = trunc(quantity)),
    price numeric(28, 10) NOT NULL CHECK (price > 0),
    fee numeric(28, 10) NOT NULL CHECK (fee >= 0),
    vat numeric(28, 10) NOT NULL CHECK (vat >= 0),
    trade_date date NOT NULL,
    recorded_by uuid NOT NULL REFERENCES "user",
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (order_id, workspace_id) REFERENCES trade_order (id, workspace_id)
);
CREATE INDEX ON practice_fill (order_id);

DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['second_factor', 'recovery_code', 'trading_control', 'trading_limits',
        'trading_limits_listing', 'trading_fees', 'sale_tax_rate', 'investment_rules', 'investment_target',
        'order_proposal', 'trade_order', 'trading_request', 'order_terms', 'order_approval', 'order_event',
        'practice_fill'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('GRANT SELECT, INSERT ON %I TO app', t);
        IF t IN ('trading_limits_listing', 'sale_tax_rate', 'investment_target', 'order_terms') THEN
            -- La llave foránea no aplica RLS: la política exige que el ETF sea visible
            EXECUTE format('CREATE POLICY own ON %I USING (workspace_id = current_workspace())
                WITH CHECK (workspace_id = current_workspace()
                            AND EXISTS (SELECT 1 FROM listing l WHERE l.id = listing_id))', t);
        ELSE
            EXECUTE format('CREATE POLICY own ON %I USING (workspace_id = current_workspace())
                            WITH CHECK (workspace_id = current_workspace())', t);
        END IF;
        IF t NOT IN ('second_factor', 'recovery_code') THEN
            EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON %I
                            FOR EACH STATEMENT EXECUTE FUNCTION forbid_change()', t);
        END IF;
    END LOOP;
END $$;
GRANT UPDATE (status, last_step, failures, locked_until, activated_at) ON second_factor TO app;
GRANT UPDATE (used_at) ON recovery_code TO app;

ALTER TABLE transaction
    ADD COLUMN order_id uuid,
    ADD FOREIGN KEY (order_id, workspace_id) REFERENCES trade_order (id, workspace_id),
    ADD CONSTRAINT transaction_order_check CHECK (order_id IS NULL OR type IN ('BUY', 'SELL', 'REVERSAL')),
    -- Un split se compara con la hora de los términos de una orden: debe contar cuándo se escribió
    ALTER COLUMN recorded_at SET DEFAULT clock_timestamp();
CREATE INDEX ON transaction (order_id) WHERE order_id IS NOT NULL;
ALTER TABLE transaction_draft ADD COLUMN deviations jsonb NOT NULL DEFAULT '[]';

ALTER TABLE api_token ADD COLUMN can_prepare boolean NOT NULL DEFAULT false;

-- Vuelve a comprobar la contraseña de quien ya inició sesión, solo en su espacio
CREATE FUNCTION find_password_hash(p_user_id uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT u.password_hash
    FROM public."user" u JOIN public.membership m ON m.user_id = u.id
    WHERE u.id = p_user_id AND m.workspace_id = public.current_workspace() AND u.is_active
$$;

GRANT CREATE ON SCHEMA public TO identity_resolver;
SET LOCAL ROLE identity_resolver;
DROP FUNCTION resolve_api_token(text);
RESET ROLE;
CREATE FUNCTION resolve_api_token(p_token_hash text)
RETURNS TABLE (token_id uuid, user_id uuid, workspace_id uuid, can_prepare boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT t.id, t.user_id, t.workspace_id, t.can_prepare
    FROM public.api_token t JOIN public."user" u ON u.id = t.user_id
    WHERE t.token_hash = p_token_hash AND t.revoked_at IS NULL AND t.expires_at > now() AND u.is_active
$$;
ALTER FUNCTION resolve_api_token(text) OWNER TO identity_resolver;
ALTER FUNCTION find_password_hash(uuid) OWNER TO identity_resolver;
REVOKE CREATE ON SCHEMA public FROM identity_resolver;
SET LOCAL ROLE identity_resolver;
REVOKE ALL ON FUNCTION resolve_api_token(text), find_password_hash(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION resolve_api_token(text), find_password_hash(uuid) TO app;
RESET ROLE;
"""


def upgrade():
    # Directo al controlador: varias sentencias, sin interpretar % ni :
    op.get_bind().connection.driver_connection.execute(SQL)
