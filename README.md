# Resume Matching API

[![Tests and security](https://github.com/liamshahgholidev/resume-matching-api/actions/workflows/ci.yml/badge.svg)](https://github.com/liamshahgholidev/resume-matching-api/actions/workflows/ci.yml)

An applicant-owned backend that compares a resume with a job description using transparent, deterministic technical-skill coverage. Built by [Liam Shah](https://github.com/liamshahgholidev) as a portfolio project at the intersection of backend engineering and applied text processing.

## What it does

- Accepts pasted resume text or a TXT, PDF, or DOCX document.
- Normalizes and recognizes a versioned dictionary of technical skills and aliases.
- Reports matched and missing recognized skills, without inventing skills or scores.
- Persists only canonical skill names, job state, and results; never stores the uploaded resume, its filename, or job description as application records.
- Executes scoring through a Celery queue with bounded retries, database-owned leases, and recovery after worker/broker failure.
- Isolates each account's analyses via JWT authentication and owner-scoped queries.

This is a self-assessment tool for applicants, not an ATS, a hiring recommendation, or a model of candidate quality. It does not use an LLM. Mentioning a term is not evidence of proficiency.

## Architecture

```mermaid
flowchart LR
    Client -->|JWT and text or upload| API[Django REST API]
    API -->|temporary bytes| Parser[Bounded subprocess parser]
    Parser -->|extracted text| API
    API -->|canonical skills only| DB[(PostgreSQL)]
    API -->|analysis UUID| Broker[(Redis)]
    Broker --> Worker[Celery worker]
    Worker -->|fenced claim and result| DB
    Beat[Celery Beat] -->|recover queued / expired jobs| Broker
    DB --> API
```

Python · Django · Django REST Framework · PostgreSQL · Redis · Celery · Simple JWT · OpenAPI · Docker · GitHub Actions

## Run locally

Requires Docker and Docker Compose. Generate a new secret and database password (do not commit `.env`):

```bash
git clone https://github.com/liamshahgholidev/resume-matching-api.git
cd resume-matching-api
python -c 'import secrets; print("DJANGO_SECRET_KEY="+secrets.token_urlsafe(64)); print("POSTGRES_PASSWORD="+secrets.token_urlsafe(32)); print("DJANGO_DEBUG=true"); print("DJANGO_SECURE_SSL_REDIRECT=false")' > .env
docker compose up --build
```

The development service binds to `127.0.0.1:8000`. Browse [Swagger UI](http://localhost:8000/api/docs/) or download the [OpenAPI contract](docs/openapi.yaml). The compose stack is a local demo, not a production deployment.

### Example flow

Register your own local test account:

```bash
curl -X POST http://localhost:8000/api/auth/register/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"applicant@example.test","password":"change-this-local-demo-password"}'

curl -X POST http://localhost:8000/api/auth/token/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"applicant@example.test","password":"change-this-local-demo-password"}'
```

Set `TOKEN` to the returned access token. Submit the synthetic example:

```bash
curl -X POST http://localhost:8000/api/analyses/ \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"resume_text":"Python, Django, PostgreSQL, Docker","job_description":"Python, Django, PostgreSQL, Redis"}'
```

Alternatively submit a file:

```bash
curl -X POST http://localhost:8000/api/analyses/ \
  -H "Authorization: Bearer $TOKEN" \
  -F 'resume_file=@examples/resume.txt' \
  -F 'job_description=<examples/job.txt'
```

Both requests return HTTP 202 and an analysis UUID. Poll the detail endpoint until completed:

```bash
curl http://localhost:8000/api/analyses/ANALYSIS_UUID/ \
  -H "Authorization: Bearer $TOKEN"
```

For the JSON example, coverage is **75%**: three of the four recognized target skills. Redis is the missing recognized skill. If no target skills are recognized, the coverage is null rather than zero. The percentage is not an employability prediction.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /api/auth/register/ | Create account |
| POST | /api/auth/token/ | Issue access and refresh tokens |
| POST | /api/auth/token/refresh/ | Rotate refresh token |
| POST | /api/auth/logout/ | Revoke own refresh token |
| GET | /api/me/ | Current account |
| POST | /api/analyses/ | Submit one resume plus target description |
| GET | /api/analyses/ | Paginated own analyses |
| GET | /api/analyses/{uuid}/ | Poll status and retrieve result |
| DELETE | /api/analyses/{uuid}/ | Delete own analysis |
| POST | /api/analyses/{uuid}/retry/ | Retry a failed analysis |

## Tests

The GitHub Actions workflow runs system checks, migration drift detection, OpenAPI validation, PostgreSQL concurrency tests, Redis/Celery broker integration and dependency auditing.

For a lightweight local test run with Python 3.12:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')"
export MATCHING_SQLITE=true DJANGO_SECURE_SSL_REDIRECT=false
python manage.py test
```

PostgreSQL and live-broker tests are skipped in SQLite mode. See [architecture and trade-offs](docs/architecture.md) and [security considerations](SECURITY.md).

## Scope and limitations

The dictionary covers a bounded set of mostly English technical terms. It cannot infer semantic similarity, proficiency, negation, or career fit. It is intentionally transparent and is not an automated decision system. Scanned PDFs without selectable text require separate OCR, which is not implemented. Never upload another person's resume without authorization.
