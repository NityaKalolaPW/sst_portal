-- Additive migration only. No DRIP, existing SST, shared Auth or extensions changes.
CREATE TABLE sst_connect.catalog_sync_runs (
    id uuid PRIMARY KEY,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text NOT NULL CHECK (status IN ('running','success','failed')),
    summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_code text
);
CREATE INDEX catalog_sync_runs_latest ON sst_connect.catalog_sync_runs(finished_at DESC) WHERE status='success';
CREATE TABLE sst_connect.catalog_batches (
    batch_id text PRIMARY KEY CHECK (batch_id ~ '^[0-9a-f]{24}$'),
    name text NOT NULL,
    payload jsonb NOT NULL CHECK (coalesce(payload->>'status'='Active' AND payload->>'_id'=batch_id,false)),
    content_hash text NOT NULL,
    source_observed_at timestamptz NOT NULL,
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    changed_at timestamptz NOT NULL DEFAULT now(),
    last_seen_run uuid NOT NULL REFERENCES sst_connect.catalog_sync_runs(id)
);
CREATE INDEX catalog_batches_last_run ON sst_connect.catalog_batches(last_seen_run);
ALTER TABLE sst_connect.catalog_sync_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE sst_connect.catalog_batches ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON sst_connect.catalog_sync_runs,sst_connect.catalog_batches FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE ON sst_connect.catalog_sync_runs,sst_connect.catalog_batches TO sst_connect_backend;
CREATE POLICY catalog_runs_backend ON sst_connect.catalog_sync_runs TO sst_connect_backend USING (true) WITH CHECK (true);
CREATE POLICY catalog_batches_backend ON sst_connect.catalog_batches TO sst_connect_backend USING (true) WITH CHECK (true);
