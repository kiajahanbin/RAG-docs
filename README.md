# Danasand — Persian Document AI

A multi-tenant platform for document processing, Persian OCR, lexical and vector search, source-cited conversations, summarization, and document comparison. Platform administrators can configure AI connections, assign models to each operation, and set provider failover priorities.

**Status:** Available for local deployment. Production acceptance and the human usability pilot are not yet complete. Dated reports in `docs/` record development evidence; they do not guarantee production quality or capacity. See [limitations](docs/limitations.md) and the [latest response recovery and OCR report](docs/response-recovery-ocr-20261211.md).

## Quick start: Windows / PowerShell

Prerequisites: Git, Python 3.14 available as `python`, Docker Desktop running Linux containers with Compose v2, and internet access to download images and dependencies. Local ports 8000 and 55432 must be available. An AI API key is not required for the basic installation.

```powershell
git clone https://github.com/kiajahanbin/RAG-docs.git
cd RAG-docs
./scripts/start-local.ps1
```

The script creates a virtual environment, installs pinned dependencies, generates missing local secrets, provisions PostgreSQL/Redis and restricted database roles, applies migrations, and starts the services. It also registers the document converter as a Windows scheduled task named `DanasandLocalConverter`. Existing secrets and data are preserved. If PowerShell blocks script execution, run the following in the same terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
./scripts/start-local.ps1
```

On an empty database, create your account and organization interactively:

```powershell
docker compose --env-file .env run --rm migration python manage.py bootstrap_admin
```

Open **http://127.0.0.1:8000**. There is no default account or password. Enroll in MFA through account security first. Then grant platform administration access, replacing `YOUR_USERNAME` with your account name:

```powershell
docker compose --env-file .env run --rm migration python manage.py set_supervisor YOUR_USERNAME
```

**[Detailed setup and AI activation guide (Persian)](docs/setup-fa.md)**

## AI connections

AI is disabled by default. Configure logical model identifiers, model allowlists, and the required feature flags in `.env`, then recreate the application services. Enter your own API key at **`/supervisor/ai-connections/`** and test each selected operation. Chat, embeddings, and reranking are configured independently. OCR uses Tesseract in the local converter.

- [Providers, Ollama, and failover (Persian)](docs/ai-connections.md)
- [Cost controls (Persian)](docs/ai-cost-control.md)
- [User guide (Persian)](docs/user-guide-fa.md) and [administrator guide (Persian)](docs/admin-guide-fa.md)

## Checks and tests

After setup, run:

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env exec web python manage.py check
docker compose --env-file .env run --rm migration python manage.py makemigrations --check --dry-run
./.venv/Scripts/python.exe scripts/test_postgres.py
Invoke-RestMethod http://127.0.0.1:8000/health/
```

Tests use a separate test database. Live AI evaluation tools run separately and may incur charges on your provider account.

## Project structure and private data

| Directory | Contents |
| --- | --- |
| `app/` | Application code, migrations, templates, static assets, and evaluation datasets |
| `tests/` | Automated tests |
| `scripts/` | Setup, operations, and verification tools |
| `deploy/` | Document converter image definition |
| `docs/` | Guides and development reports |

The repository includes the complete source code and an `.env.example` template with empty secret fields. The actual `.env`, personal API keys, databases and their stored credentials, customer documents, backups, virtual environment, and local outputs are excluded. Historical references to `var/verification/` point to local evidence that is not included in the repository. Securely back up your installation's `.env`, especially `SECURITY_ENCRYPTION_KEY`; changing that key can make encrypted data unrecoverable.

The Compose configuration is intended for local development. Before exposing the application to the public internet, complete TLS and domain configuration, storage provisioning, secret management, backup and recovery verification, outbound network controls, and load testing in the target environment. See the [architecture](docs/architecture.md), [API documentation](docs/api.md), and [release checklist](docs/release-checklist.md).
