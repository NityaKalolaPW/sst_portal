-- Review and apply in the authorized SST schema before releasing dependent code.
-- Uses built-in PostgreSQL full text search. No shared extensions are required.
BEGIN;
CREATE FUNCTION sst_connect.batch_search_document(batch_id text, name text, payload jsonb)
RETURNS tsvector LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
  SELECT ts_delete(to_tsvector('simple', array_to_string(ARRAY(
    SELECT regexp_replace(lower(coalesce(field,'')), '[^[:alnum:]]+', ' ', 'g')
    FROM unnest(ARRAY[batch_id,name,payload->>'batchName',payload->>'batchCode',
      payload->>'primaryExam',payload->>'exam','class ' || coalesce(payload->>'class',''),
      payload->>'board',payload->>'language',payload->>'mode']) AS fields(field)
  ), ' sstfieldseparator ')), 'sstfieldseparator');
$$;
REVOKE ALL ON FUNCTION sst_connect.batch_search_document(text,text,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION sst_connect.batch_search_document(text,text,jsonb) TO sst_connect_backend;
ALTER TABLE sst_connect.catalog_batches
  ADD COLUMN search_document tsvector GENERATED ALWAYS AS (sst_connect.batch_search_document(batch_id,name,payload)) STORED;
CREATE INDEX catalog_batches_search_document_idx ON sst_connect.catalog_batches USING gin (search_document);

CREATE TABLE sst_connect.test_series_runs (
  run_id uuid PRIMARY KEY REFERENCES sst_connect.catalog_sync_runs(id),
  status text NOT NULL CHECK (status IN ('ok','unavailable')),
  observed_at timestamptz,
  baseline_at timestamptz,
  format_version integer,
  includes_passes boolean NOT NULL DEFAULT false,
  detail_failures jsonb NOT NULL DEFAULT '[]',
  alerts jsonb NOT NULL DEFAULT '[]'
);
CREATE TABLE sst_connect.test_series_items (
  run_id uuid NOT NULL REFERENCES sst_connect.test_series_runs(run_id),
  position integer NOT NULL,
  payload jsonb NOT NULL,
  PRIMARY KEY (run_id,position)
);
CREATE TABLE sst_connect.test_series_pages (
  run_id uuid NOT NULL REFERENCES sst_connect.test_series_runs(run_id),
  source_url text NOT NULL,
  payload jsonb NOT NULL,
  PRIMARY KEY (run_id,source_url)
);
CREATE INDEX test_series_runs_observed_idx ON sst_connect.test_series_runs(observed_at DESC) WHERE status='ok';

-- Retain historic JSON for review. Only successful parent rows are eligible for backfill.
INSERT INTO sst_connect.test_series_runs
  (run_id,status,observed_at,baseline_at,format_version,includes_passes,detail_failures,alerts)
SELECT id,s->>'status',(s->>'observedAt')::timestamptz,(s->>'baselineAt')::timestamptz,
       (s->>'formatVersion')::integer,coalesce((s->>'includesPasses')::boolean,false),
       coalesce(s->'detailFailures','[]'),coalesce(s->'alerts','[]')
FROM sst_connect.catalog_sync_runs r
CROSS JOIN LATERAL (SELECT r.summary->'testSeriesSnapshot' AS s) AS legacy
WHERE r.status='success' AND s->>'status' IN ('ok','unavailable');
INSERT INTO sst_connect.test_series_items(run_id,position,payload)
SELECT s.run_id,i.position,i.payload FROM sst_connect.test_series_runs s
JOIN sst_connect.catalog_sync_runs r ON r.id=s.run_id
CROSS JOIN LATERAL jsonb_array_elements(r.summary->'testSeriesSnapshot'->'items') WITH ORDINALITY AS i(payload,position)
WHERE s.status='ok';
INSERT INTO sst_connect.test_series_pages(run_id,source_url,payload)
SELECT s.run_id,p.url,p.payload FROM sst_connect.test_series_runs s
JOIN sst_connect.catalog_sync_runs r ON r.id=s.run_id
CROSS JOIN LATERAL jsonb_each(r.summary->'testSeriesSnapshot'->'pageDetails') AS p(url,payload)
WHERE s.status='ok';

CREATE TABLE sst_connect.audit_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  event text NOT NULL CHECK (event IN ('issue_published','user_deactivated','user_restored','google_login_denied','directory_imported')),
  actor_id bigint,
  subject_id bigint
);
CREATE INDEX audit_events_occurred_idx ON sst_connect.audit_events(occurred_at DESC);
REVOKE ALL ON sst_connect.test_series_runs,sst_connect.test_series_items,sst_connect.test_series_pages,sst_connect.audit_events
  FROM PUBLIC,anon,authenticated,sst_connect_backend;
GRANT SELECT,INSERT ON sst_connect.test_series_runs,sst_connect.test_series_items,sst_connect.test_series_pages TO sst_connect_backend;
GRANT INSERT ON sst_connect.audit_events TO sst_connect_backend;
GRANT USAGE ON SEQUENCE sst_connect.audit_events_id_seq TO sst_connect_backend;
ALTER TABLE sst_connect.test_series_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE sst_connect.test_series_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE sst_connect.test_series_pages ENABLE ROW LEVEL SECURITY;
ALTER TABLE sst_connect.audit_events ENABLE ROW LEVEL SECURITY;
CREATE POLICY backend_only ON sst_connect.test_series_runs TO sst_connect_backend USING(true) WITH CHECK(true);
CREATE POLICY backend_only ON sst_connect.test_series_items TO sst_connect_backend USING(true) WITH CHECK(true);
CREATE POLICY backend_only ON sst_connect.test_series_pages TO sst_connect_backend USING(true) WITH CHECK(true);
CREATE POLICY backend_append ON sst_connect.audit_events FOR INSERT TO sst_connect_backend WITH CHECK(true);
CREATE FUNCTION sst_connect.audit_directory_write()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  IF TG_OP='INSERT' OR NEW.payload IS DISTINCT FROM OLD.payload THEN
    INSERT INTO sst_connect.audit_events(event,subject_id) VALUES('directory_imported',NEW.id);
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION sst_connect.audit_directory_write() FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION sst_connect.audit_directory_write() TO sst_connect_backend;
CREATE TRIGGER directory_import_audit AFTER INSERT OR UPDATE OF payload ON sst_connect.directory
  FOR EACH ROW EXECUTE FUNCTION sst_connect.audit_directory_write();
CREATE INDEX sessions_expiry_idx ON sst_connect.sessions(expires_at);
CREATE INDEX invites_expiry_idx ON sst_connect.invites(expires_at);
COMMIT;
