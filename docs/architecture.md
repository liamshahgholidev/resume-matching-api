# Design notes

## Data minimization

The request accepts one resume and one target job description. Text extraction and dictionary matching happen at submission. The database stores the account, canonical recognized skills, timestamps, processing state, and result only. A Celery message contains only an analysis UUID. File contents and job descriptions are not passed through the broker or persisted as application records.

Requests and parser I/O use transient memory; Django may use a temporary upload file. This is not a guarantee of forensic secure deletion. Account email addresses, recognized skills, and derived results are still personal data. Users can delete their own analysis. Operators must configure retention, backups and deletion handling separately.

## Matching

1. Normalize Unicode NFKC, case-fold, and collapse whitespace.
2. Match fixed technical aliases at token boundaries. Prefer longer overlapping phrases.
3. Deduplicate canonical skills and intersect candidate and target sets.
4. Coverage = 100 × recognized matched skills / recognized target skills; round to one decimal. An empty target set yields null and an explicit status.

This is exact dictionary coverage, not an embedding model. A skill mentioned in a negated sentence may still count. Explicitly nested terms may be suppressed. Unknown skills are not inferred. The ontology version accompanies every result.

## Asynchronous workflow

A transaction creates the queued analysis, and dispatch occurs after commit. Workers claim the analysis under a PostgreSQL row lock with an expiring lease and unique fencing token. A completed or actively leased task is a no-op. Completion only succeeds when the current token and lease match. Periodic recovery redispatches queued and expired claims, keeping the database the source of truth when the broker restarts. Duplicate messages are safe; processing attempts are bounded. A failed analysis can be explicitly retried by its owner.

SQLite is supported only for basic development tests; it cannot establish PostgreSQL locking behavior.

## Resource limits

Uploads: 2 MiB; extracted text: 40,000 characters; target description: 20,000 characters. PDF: up to 20 pages, not encrypted. DOCX: up to 150 ZIP entries, 12 MiB declared expanded size, 4 MiB document XML, no encrypted entries or macro project. Parsing is done in a separate Python process with an 8-second timeout, credential-stripped environment and POSIX CPU/address-space limits where supported. No remote URLs or external models are queried.

The subprocess is a defense-in-depth boundary, not an OS-level sandbox. A production service should additionally isolate document parsing with its own unprivileged container, read-only filesystem, no network, and resource quotas.
