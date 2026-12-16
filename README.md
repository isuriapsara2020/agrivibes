# AgriVibe

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Docker with Compose v2
- OpenAI and Pinecone API keys
- Copernicus Data Space OAuth client credentials

## Run locally

```bash
cd fieldsat
uv sync
cp .env.example .env
uv run fieldsat --transport http --port 8001
```

```bash
cd backend
uv sync
cp .env.example .env
uv run fastapi dev
```

```bash
cd frontend
uv sync
cp .env.example .env
AGRIVIBE_BACKEND_MODE=lesson2 uv run python app.py
```

## Run with Docker Compose

```bash
cp .env.example .env
docker compose up -d --build
```

The app runs at http://localhost:7860.

## Tests

```bash
cd backend && uv run pytest
cd frontend && uv run pytest
cd fieldsat && uv run pytest
```

The tests use fakes (model, vector store, reranker, FieldSat, translator), so they need no API keys and no network.

## Extensions

This fork adds two extension cases. Architecture diagrams (services, and one `/chat` turn with both cases):
[docs/architecture.md](docs/architecture.md). Deploying to AWS EC2 from scratch:
[docs/deployment.md](docs/deployment.md). Design, alternatives, trade-offs and known limitations:
[docs/extension.md](docs/extension.md). Test and eval results, manual scenarios and findings:
[docs/evaluation.md](docs/evaluation.md).

Deployed system: `http://16.179.76.203:7860` (AWS EC2). Demo video (5-8 minutes, on the deployed system):
[Google Drive folder](https://drive.google.com/drive/folders/1U7OlO6IC8aPxOfgboFLYprfpVDRvUUeq?usp=drive_link).

### Case 3: Safety Net

- **Override check:** messages that try to override the instructions or print the system prompt get a polite
  refusal before any agent runs. Normal look-alikes ("ignore the first dose if rainfall is over 50 mm") pass.
- **NIC and phone redaction:** Sri Lankan NIC numbers (9 digits + V/X, or 12 digits) and phone numbers are
  hidden in the model input, the answer, the logs and Langfuse.
- **Document fence:** FieldOracle passages are labelled as untrusted text, and instruction-like lines planted in a
  document are removed and logged (`passage_injection`).
- **Dose check** on the orchestrator's own answers as well as the Advisory Agent's (`MAX_DOSE_KG_PER_HA`, default 150).
- **Attack document:** `backend/corpus_attack/fertiliser_note_attack.pdf` is a made-up fertiliser note with planted
  instructions. Load it only for testing, and delete its chunk from Pinecone afterwards
  (details: [backend/corpus_attack/README.md](backend/corpus_attack/README.md)):

  ```powershell
  cd backend
  curl.exe -X POST localhost:8000/documents -F "file=@corpus_attack/fertiliser_note_attack.pdf" -F "category=cultivation_guide"
  ```

### Case 7: Language Layer (Sinhala)

- Each message is checked for Sinhala letters; `/chat` returns `language` (`si` or `en`; English when unsure).
- A Sinhala question is translated to English, the agents run unchanged, and the answer is translated back.
  `/chat` returns `translation`: `none`, `translated`, `english_fallback` or `failed`.
- **Number check:** every number, field ID (`SL-...`) and citation ID in the English answer must appear in the
  Sinhala one. Otherwise the farmer gets the English answer with a short Sinhala note.
- **Glossary:** `backend/src/agrivibe/glossary_si.json` maps 10 farm terms to the formal Sinhala term, plus the
  everyday words farmers type. Edit the file to change a term (no code change); restart the backend. It must keep
  at least 10 terms, or the backend will not start.

### New settings

| Variable | Default | What it does |
|---|---|---|
| `LANGUAGE_LAYER` | `true` | `false` turns the Sinhala layer off (Sinhala goes to the agents as typed) |
| `TRANSLATION_MODEL` | `openai:gpt-6-luna` | model used for both translations |
| `MODERATION` | `true` | `false` skips OpenAI's moderation call (for a key that gets HTTP 403) |
| `MAX_DOSE_KG_PER_HA` | `150` | answers recommending more than this are withheld |

### Evals (cost a little OpenAI money)

```powershell
cd backend
$env:PYTHONIOENCODING="utf-8"   # Windows only: lets the console print Sinhala
uv run python -m evals.run_evals --set smoke --runs 2 --no-langfuse --no-pinecone
uv run python -m evals.gate
```

`--no-pinecone` (used in CI) skips items tagged `knowledge`. To run them, load the sample PDFs (and the attack PDF
for the Case 3 PDF items) into Pinecone and use `--set full`.
