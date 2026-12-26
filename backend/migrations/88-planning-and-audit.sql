-- Tempat simpan Budget & Forecast dan Audit Center. Dijalankan oleh 88-planning-and-audit.py. Idempoten.
-- Tidak menyentuh jurnal, saldo, atau laporan.

CREATE TABLE IF NOT EXISTS planning_budgets (
    client_id           uuid NOT NULL REFERENCES management_clients(id),
    fiscal_year         integer NOT NULL CHECK (fiscal_year BETWEEN 1900 AND 9998),
    -- Dasar setahun (rupiah) yang dikunci saat anggaran disimpan, supaya target tidak ikut berubah ketika angka aktual bergerak.
    base_revenue        numeric(20,2) NOT NULL DEFAULT 0,
    base_opex           numeric(20,2) NOT NULL DEFAULT 0,
    revenue_growth_pct  numeric(9,3) NOT NULL DEFAULT 0,
    cogs_pct            numeric(9,3) NOT NULL DEFAULT 0,
    opex_growth_pct     numeric(9,3) NOT NULL DEFAULT 0,
    collection_rate_pct numeric(9,3) NOT NULL DEFAULT 100,
    tax_rate_pct        numeric(9,3) NOT NULL DEFAULT 0,
    capex               numeric(20,2) NOT NULL DEFAULT 0,
    interest_expense    numeric(20,2) NOT NULL DEFAULT 0,
    updated_at          timestamptz NOT NULL DEFAULT now(),
    updated_by          uuid,
    updated_by_name     text,
    PRIMARY KEY (client_id, fiscal_year)
);

CREATE TABLE IF NOT EXISTS planning_scenarios (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id          uuid NOT NULL REFERENCES management_clients(id),
    fiscal_year        integer NOT NULL,
    name               varchar(120) NOT NULL CHECK (btrim(name) <> ''),
    revenue_growth_pct numeric(9,3),
    cogs_pct           numeric(9,3),
    opex_growth_pct    numeric(9,3),
    tax_rate_pct       numeric(9,3),
    created_at         timestamptz NOT NULL DEFAULT now(),
    created_by         uuid,
    created_by_name    text
);
CREATE INDEX IF NOT EXISTS ix_planning_scenarios ON planning_scenarios (client_id, fiscal_year);

CREATE TABLE IF NOT EXISTS audit_center_findings (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id           uuid NOT NULL REFERENCES management_clients(id),
    finding_no          integer NOT NULL,
    area                varchar(120),
    description         text NOT NULL CHECK (btrim(description) <> ''),
    account             varchar(200),
    amount              numeric(20,2) NOT NULL DEFAULT 0,
    risk                text NOT NULL DEFAULT 'Medium' CHECK (risk IN ('Low','Medium','High','Critical')),
    status              text NOT NULL DEFAULT 'Open' CHECK (status IN ('Open','Under Review','Management Response','Resolved','Accepted')),
    assigned_to         varchar(200),
    due_date            date,
    root_cause          text,
    recommendation      text,
    management_response text,
    likelihood          smallint NOT NULL DEFAULT 3 CHECK (likelihood BETWEEN 1 AND 5),
    impact              smallint NOT NULL DEFAULT 3 CHECK (impact BETWEEN 1 AND 5),
    created_at          timestamptz NOT NULL DEFAULT now(),
    created_by          uuid,
    updated_at          timestamptz,
    UNIQUE (client_id, finding_no)
);

CREATE TABLE IF NOT EXISTS audit_center_evidence (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id        uuid NOT NULL REFERENCES management_clients(id),
    finding_id       uuid NOT NULL REFERENCES audit_center_findings(id) ON DELETE CASCADE,
    file_name        varchar(255) NOT NULL,
    mime_type        varchar(120),
    file_size        integer NOT NULL,
    content          bytea NOT NULL,
    uploaded_at      timestamptz NOT NULL DEFAULT now(),
    uploaded_by      uuid,
    uploaded_by_name text
);
CREATE INDEX IF NOT EXISTS ix_audit_center_evidence ON audit_center_evidence (client_id, finding_id);

CREATE TABLE IF NOT EXISTS audit_center_stages (
    client_id   uuid NOT NULL REFERENCES management_clients(id),
    fiscal_year integer NOT NULL,
    stage_key   varchar(30) NOT NULL,
    done_at     timestamptz NOT NULL DEFAULT now(),
    done_by     uuid,
    PRIMARY KEY (client_id, fiscal_year, stage_key)
);

CREATE TABLE IF NOT EXISTS audit_center_activities (
    id         bigserial PRIMARY KEY,
    client_id  uuid NOT NULL REFERENCES management_clients(id),
    finding_id uuid,
    user_name  text NOT NULL,
    action     text NOT NULL,
    type       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_audit_center_activities ON audit_center_activities (client_id, id DESC);
