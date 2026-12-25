CREATE TABLE itats_v2.local_sync (
    u INTEGER PRIMARY KEY REFERENCES itats_v2.users(id) ON DELETE CASCADE,
    pair_hash TEXT, pair_until DOUBLE PRECISION,
    device_hash TEXT, synced DOUBLE PRECISION, status TEXT
);
ALTER TABLE itats_v2.local_sync ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON itats_v2.local_sync FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON itats_v2.local_sync TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.local_sync FOR ALL TO itats_v2_app
    USING (true) WITH CHECK (true);
