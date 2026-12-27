-- SST-only additive migration. No access to DRIP tables or shared Auth settings.
CREATE TABLE sst_connect.catalog_change_alerts (
  run_id uuid NOT NULL REFERENCES sst_connect.catalog_sync_runs(id),
  batch_id text NOT NULL CHECK (batch_id ~ '^[0-9a-f]{24}$'),
  batch_name text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('new', 'changed')),
  changes jsonb NOT NULL CHECK (jsonb_typeof(changes) = 'array'),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (run_id, batch_id)
);
CREATE INDEX catalog_change_alerts_recent ON sst_connect.catalog_change_alerts (created_at DESC, batch_id);
ALTER TABLE sst_connect.catalog_change_alerts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON sst_connect.catalog_change_alerts FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON sst_connect.catalog_change_alerts TO sst_connect_backend;
CREATE POLICY catalog_alerts_backend ON sst_connect.catalog_change_alerts TO sst_connect_backend USING (true) WITH CHECK (true);
