-- Additive SST-only migration. Does not change shared Supabase Auth settings.
CREATE TABLE sst_connect.google_identities (
  google_sub text PRIMARY KEY CHECK(length(google_sub) BETWEEN 1 AND 255),
  user_id bigint NOT NULL UNIQUE REFERENCES sst_connect.users(id),
  email text NOT NULL UNIQUE CHECK(email = lower(email) AND email LIKE '%@pw.live'),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE sst_connect.google_login_flows (
  binding_hash text PRIMARY KEY,
  nonce_hash text NOT NULL,
  expires_at timestamptz NOT NULL
);
CREATE INDEX google_login_flows_expiry_idx ON sst_connect.google_login_flows(expires_at);
REVOKE ALL ON sst_connect.google_identities, sst_connect.google_login_flows FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON sst_connect.google_identities, sst_connect.google_login_flows TO sst_connect_backend;
ALTER TABLE sst_connect.google_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE sst_connect.google_login_flows ENABLE ROW LEVEL SECURITY;
CREATE POLICY backend_only ON sst_connect.google_identities TO sst_connect_backend USING(true) WITH CHECK(true);
CREATE POLICY backend_only ON sst_connect.google_login_flows TO sst_connect_backend USING(true) WITH CHECK(true);
