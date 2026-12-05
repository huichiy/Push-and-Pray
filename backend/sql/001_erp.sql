-- Apply as the database owner to a dedicated mock ERP database.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS erp;

CREATE TABLE IF NOT EXISTS erp.customers (
    id text PRIMARY KEY, name text NOT NULL, email text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS erp.parts (
    id text PRIMARY KEY, name text NOT NULL, material text NOT NULL,
    thickness_mm numeric NOT NULL CHECK (thickness_mm > 0),
    standard_lead_time_days integer NOT NULL CHECK (standard_lead_time_days >= 0),
    embedding vector(256)
);
CREATE TABLE IF NOT EXISTS erp.components (
    id text PRIMARY KEY, name text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('material', 'processing', 'bought_out_item'))
);
CREATE TABLE IF NOT EXISTS erp.bom (
    id text PRIMARY KEY, part_id text NOT NULL REFERENCES erp.parts,
    component_id text NOT NULL REFERENCES erp.components,
    quantity_per_part numeric NOT NULL CHECK (quantity_per_part > 0)
);
CREATE TABLE IF NOT EXISTS erp.component_prices (
    id text PRIMARY KEY, component_id text NOT NULL REFERENCES erp.components,
    effective_on date NOT NULL, unit_cost numeric NOT NULL CHECK (unit_cost >= 0),
    UNIQUE(component_id, effective_on)
);
CREATE TABLE IF NOT EXISTS erp.past_quotes (
    id text PRIMARY KEY, customer_id text NOT NULL REFERENCES erp.customers,
    part_id text NOT NULL REFERENCES erp.parts, quantity integer NOT NULL CHECK (quantity > 0),
    unit_price numeric NOT NULL CHECK (unit_price >= 0),
    unit_cost numeric NOT NULL CHECK (unit_cost >= 0), quoted_on date NOT NULL
);
CREATE INDEX IF NOT EXISTS past_quotes_lookup ON erp.past_quotes(customer_id, part_id, quoted_on DESC);

DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'erp_reader') THEN
        CREATE ROLE erp_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END $$;
ALTER ROLE erp_reader SET default_transaction_read_only = on;
REVOKE ALL ON SCHEMA erp FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA erp FROM PUBLIC, erp_reader;
GRANT USAGE ON SCHEMA erp TO erp_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA erp TO erp_reader;
-- Set the erp_reader password separately; never commit credentials.
