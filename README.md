<p align="center">
  <img src="docs/assets/danasand-banner.svg" alt="Danasand — Your documents. Answers with evidence." width="100%">
</p>

<h1 align="center">Danasand · Persian Document AI</h1>

<p align="center">Search your documents. Ask focused questions. Follow the evidence.<br>
A self-hosted workspace for Persian document search, cited answers, summaries, and comparisons.</p>

<p align="center">
  <a href="#quick-start-windows--powershell">Get started</a> ·
  <a href="#what-you-can-do">Explore capabilities</a> ·
  <a href="#documentation">Read the docs</a> ·
  <a href="#project-status">See evaluation results</a>
</p>

<p align="center"><strong>Persian &amp; RTL</strong> &nbsp; / &nbsp; <strong>Self-hosted</strong> &nbsp; / &nbsp; <strong>Multiple AI providers</strong> &nbsp; / &nbsp; <strong>Development preview</strong></p>

---

## From files to evidence you can inspect

Contracts, policies, and scanned documents hold useful answers—but finding the right passage takes work. Danasand brings document processing, search, and AI-assisted reading into an organization workspace, with references that let you return to the supporting source.

Built for teams working with Persian documents and developers who want to run and inspect the application themselves. The interface supports Persian right-to-left workflows; this overview is in English, with detailed operational guides in Persian.

## What you can do

| Your task | How Danasand helps |
| :--- | :--- |
| **Find a relevant passage** | Combine lexical search with configured vector retrieval and reranking. |
| **Ask a document a question** | Get source-cited answers with explicit handling of missing evidence. |
| **Read a long document** | Generate summaries, with staged analysis for longer inputs and source-coverage information. |
| **Compare documents** | Explore similarities, differences, and possible conflicts using evidence from selected sources. |
| **Work with scanned material** | Run local Persian OCR and surface uncertainty around extracted numbers. See the [current OCR limits](docs/response-recovery-ocr-20261211.md#ocr-actual-image-recognition). |
| **Work across organizations** | Use organization-scoped permissions and source-access rechecks before answer delivery. |
| **Choose your AI connection** | Configure chat, embeddings, and reranking separately; test connections and set failover priorities. |

### Questions to try with your own documents

> “What is the delivery deadline, and under what conditions can it be extended?”
>
> “Compare the payment terms in these two contracts and cite both documents.”
>
> “Does this document specify a late-payment penalty? If it does not, say what is missing.”

These are example prompts, not precomputed answers. Results depend on the uploaded evidence, extraction quality, and configured model.

## How it works

```mermaid
flowchart LR
    A[Upload documents] --> B[Extract text / local OCR]
    B --> C[Authorized lexical + vector retrieval]
    C --> D[Optional reranking]
    D --> E[Configured AI provider]
    E --> F[Validate answer and citations]
    F --> G[Recheck access and show evidence]
```

**Inside the stack:** Django · PostgreSQL / pgvector · Celery · Redis · Tesseract · Docker Compose.

Document conversion runs separately from the web application. Invalid citations and provider refusals are rejected; one bounded recovery is available for qualifying empty responses. See the [recovery design and verification](docs/response-recovery-ocr-20261211.md).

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

### Your first document

1. Complete setup and test your configured AI operations.
2. Upload a small test document and wait for processing.
3. Ask a focused question whose answer you can verify in the original.
4. Open the cited source and compare it with the answer before relying on it.

Provider presets and compatible endpoints include OpenAI-compatible gateways and Ollama. Support depends on the selected endpoint and operation; a preset does not guarantee every model or native provider API is supported. Changing the embedding model requires a compatible, separately managed index.

## Project status

**Available for local deployment; production acceptance and the customer pilot remain open.** Evaluation results are published with their failures and limits.

| Evidence | Latest recorded result | What it means |
| :--- | :--- | :--- |
| Automated regression suite | **460 passed**, followed by **61 focused checks** after the final refinement | Separate runs, not 521 distinct tests. |
| Repeated live AI evaluation | **21 / 24 passed** | One provider refusal and two vocabulary-check failures; not a production SLA. |
| Raster OCR regression set | **12 / 13 passed** | Includes a blank-page control. |
| Fresh raster OCR examples | **1 / 5 passed** | Omitted text and numeric errors remain a priority. |

The [December 11, 2026 report](docs/response-recovery-ocr-20261211.md) records these results and the date of the earlier OCR regression run. Synthetic evaluations do not establish correctness for all customer documents. Original pages remain the reference for important numbers, conditions, and exceptions.

**Next milestones**

- [ ] Improve OCR line retention, negation, decimals, and table digits against fresh scans.
- [ ] Complete human semantic review of answers and citations.
- [ ] Validate capacity, monitoring, and backup recovery in the target production environment.
- [ ] Run the prepared usability pilot with participating users.

## Documentation

| I want to… | Start here |
| :--- | :--- |
| Install and configure the app | [Setup guide · فارسی](docs/setup-fa.md) |
| Use the document workspace | [User guide · فارسی](docs/user-guide-fa.md) |
| Administer an organization | [Administrator guide · فارسی](docs/admin-guide-fa.md) |
| Connect providers or Ollama | [AI connections · فارسی](docs/ai-connections.md) |
| Understand the architecture | [Architecture and implementation contracts](docs/architecture.md) |
| Explore the API | [API documentation](docs/api.md) |
| Review measured behavior | [Latest recovery and OCR report](docs/response-recovery-ocr-20261211.md) · [Earlier AI evaluation](docs/ai-reliability-20261209.md) |
| Plan a deployment | [Release checklist](docs/release-checklist.md) · [Operations · فارسی](docs/operations-fa.md) |
| Prepare a user pilot | [Pilot protocol · فارسی](docs/usability-pilot-20261129.md) |

Some design documents describe earlier implementation stages. Use dated verification reports for the scope of completed checks.

## Checks and tests

<details>
<summary><strong>Expand developer checks</strong></summary>

After setup, run:

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env exec web python manage.py check
docker compose --env-file .env run --rm migration python manage.py makemigrations --check --dry-run
./.venv/Scripts/python.exe scripts/test_postgres.py
Invoke-RestMethod http://127.0.0.1:8000/health/
```

Tests use a separate test database. Live AI evaluation tools run separately and may incur charges on your provider account.

</details>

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

## Help improve Danasand

Found a reproducible problem or a useful workflow? [Open an issue](https://github.com/kiajahanbin/RAG-docs/issues) with the expected behavior, actual behavior, version/commit, and minimal reproduction steps. Use synthetic examples; do not attach API keys, private documents, or sensitive logs.

If the project is useful to you, a star helps others discover it.

---

<p align="center"><strong>Start with a document. Ask a focused question. Check the source.</strong></p>
