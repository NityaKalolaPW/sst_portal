# Supabase database trust anchor

`prod-ca-2021.crt` is a public CA certificate, not a private key or application credential. Downloaded over verified HTTPS on 23 December 2026 from:

https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt

Subject: Supabase Root 2021 CA, Supabase Inc. Expires: 26 April 2031 10:56:53 UTC.

SHA-256 of the exact downloaded file: `700723581420dd1ac98fd7e9ac529f0ef210eadcaf87fc868a3ad7d114c2f3b7`.

The PostgreSQL adapter defaults to this bundled trust anchor with `sslmode=verify-full`. Pooler certificates chain through Supabase Intermediate 2021 CA; the operating system's public trust bundle is insufficient. `PGSSLROOTCERT` may explicitly select a replacement CA file when the provider rotates the chain. An invalid/missing override fails closed. No certificate is downloaded during application startup.

Credential-free PostgreSQL TLS negotiation against the configured Singapore session pooler succeeded with this CA and hostname verification on 23 December 2026 (TLS 1.3). An intentionally incorrect expected hostname was rejected. These checks sent no PostgreSQL startup/authentication payload or SQL. A successful handshake does not establish database password correctness or complete the Google login test.

Provider guidance: [Supabase SSL enforcement and CA configuration](https://supabase.com/docs/guides/platform/ssl-enforcement).
