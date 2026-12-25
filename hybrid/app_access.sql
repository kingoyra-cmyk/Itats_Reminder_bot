-- Run once after creating the login itats_v2_app in Supabase Roles.
GRANT USAGE ON SCHEMA itats_v2 TO itats_v2_app;
GRANT USAGE ON SEQUENCE itats_v2.users_id_seq, itats_v2.queue_id_seq TO itats_v2_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON itats_v2.users TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.users FOR ALL TO itats_v2_app USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON itats_v2.links TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.links FOR ALL TO itats_v2_app USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON itats_v2.tasks TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.tasks FOR ALL TO itats_v2_app USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON itats_v2.queue TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.queue FOR ALL TO itats_v2_app USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON itats_v2.drafts TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.drafts FOR ALL TO itats_v2_app USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON itats_v2.attendance TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.attendance FOR ALL TO itats_v2_app USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON itats_v2.admin_config TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.admin_config FOR ALL TO itats_v2_app USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON itats_v2.seen TO itats_v2_app;
CREATE POLICY server_access ON itats_v2.seen FOR ALL TO itats_v2_app USING (true) WITH CHECK (true);
