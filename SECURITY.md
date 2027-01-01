# Security considerations

This is a portfolio demonstration; it is not a certified or penetration-tested production service.

- Secrets are required from the environment; real environment files and databases are ignored.
- Default debug is off, allowed hosts are explicit, secure cookies and HTTPS redirect are enabled by default. Local Compose intentionally uses loopback HTTP only.
- Password validation, signed short-lived access tokens, rotating and blacklisted refresh tokens, ownership-scoped analysis queries, request size bounds and application throttling are enforced.
- Uploaded resumes and raw descriptions are not stored as application records. Temporary uploads and memory are possible; protect them and never log request bodies.
- Text extraction rejects unsupported files and bounds parser resources. Do not run untrusted file parsers as part of a production system without stronger OS isolation.
- Dependencies are pinned at the direct-dependency level, audited in CI and monitored by Dependabot. Audit results reflect known advisories at the time of a run and do not prove absence of vulnerabilities.

Before public service deployment, use HTTPS, a production WSGI server, trusted proxy and edge limits, private authenticated DB and Redis, secret management, isolated file processing, verified account lifecycle, retention/backup controls and monitoring. Apply security updates regularly.

Report suspected vulnerabilities privately to the repository owner via GitHub's private vulnerability reporting (if enabled) or a private contact channel. Do not include real resumes, credentials, or other private data in public issues.
