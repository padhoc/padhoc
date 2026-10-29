-- PostgreSQL only: the read-only role Padhoc connects as. It sees the padhoc schema and
-- nothing else; the views read oap and oap_model with their owner's rights. On Trino, grant
-- the same with access control (see deploy/trino-dev/rules.json for file-based rules).

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'padhoc_reader') THEN
        CREATE ROLE padhoc_reader LOGIN PASSWORD 'reader';
    END IF;
END
$$;

REVOKE ALL ON SCHEMA oap, oap_model FROM PUBLIC;
GRANT USAGE ON SCHEMA padhoc TO padhoc_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA padhoc TO padhoc_reader;
ALTER ROLE padhoc_reader SET default_transaction_read_only = on;
