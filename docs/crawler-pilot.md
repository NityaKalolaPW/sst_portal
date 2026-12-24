# Public batch crawler pilot

The testing harness fetches at most five explicitly listed public PW batch-detail pages using Python's HTTP client. It follows current robots rules, uses verified HTTPS, limits redirects to the same allowlisted public paths, bounds response size and uses no login, cookies, proxy or recursive discovery. It extracts JSON from embedded React Flight frames without executing website JavaScript. A missing or changed payload fails for review instead of producing an empty or invented batch.

Run with an authorized local manifest containing observed public URLs:

```powershell
python scripts/crawl_batches.py --manifest local/crawler-pilot/seeds.json
```

Manifest shape (replace the placeholder with a URL actually observed on PW):

```json
[
  {"url": "https://www.pw.live/iit-jee/class-11/batches/your-observed-batch-slug"}
]
```

An optional expectedBatchId can bind a seed to previously verified identity. Output defaults to a new timestamped directory under ignored local/crawler-pilot. An explicit --output must also stay under local and must not already exist. Original HTML snapshots, hashes/fetch metadata, normalized results.json, plans.csv and a standalone review.html stay local; no importer or production API is connected to these files.

The first live five-page run on 24 December 2026 fetched JEE, NEET, School Preparation and UPSC examples. Five detail pages succeeded, returning 15 plans and 276 public comparison items. Four canonical batch IDs matched the supplied historical-price export. Prices retain source precision; absent currency remains unknown. All records are unreviewed public observations, with no inferred commercial-effective date or eligibility decision. This establishes extraction feasibility, not human website acceptance, complete catalog coverage, checkout pricing or historical eligibility.

53 Python tests pass, including the crawler's URL/redirect boundaries, split Flight frames, script non-execution, identity/plan checks, missing/invalid money handling, timezone handling and safe review output. Existing gateway/frontend checks also pass. No cloud Apify run, paid platform usage, scheduled crawl, private study-area access, Supabase change or production publication is part of this pilot.

Review each original page before approving data. In particular confirm currency, displayed rounding, plan availability, date presentation and comparison-item meaning. React's embedded representation is an implementation detail; parser/schema changes must surface for review. A supported PW API can replace this source adapter later without making copied personal session tokens part of the design.
