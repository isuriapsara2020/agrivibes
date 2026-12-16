# Deploying AgriVibe to AWS EC2

This guide redeploys the full AgriVibe stack (frontend, backend, FieldSat on live data) on one AWS EC2 server with
Docker Compose, from scratch. It records what was done for this fork on 12 December 2026; every command below was
run on the real deployment unless it is marked *not needed here*.

- **Result:** `http://<server-public-ip>:7860`, the only public address. The backend and FieldSat are reachable
  inside the Compose network only.
- **Architecture:** [docs/architecture.md](architecture.md) (diagram 1 shows the services and where they run).
- **Commands:** PowerShell lines run on your Windows PC; `bash` lines run on the server over SSH.

## 0. Before you start

| You need | Used by | Note |
|---|---|---|
| `OPENAI_API_KEY` | backend | agents, translation, embeddings, moderation |
| `PINECONE_API_KEY` | backend | the knowledge index |
| `COPERNICUS_CLIENT_ID`, `COPERNICUS_CLIENT_SECRET` | FieldSat | Copernicus Data Space → Sentinel Hub dashboard → OAuth clients (free). FieldSat in Docker is **always live** and does not start without them |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | backend | traces; this fork uses `https://cloud.langfuse.com` |
| The documents in Pinecone | backend | loaded once through `POST /documents` (README). Pinecone is a cloud service, so documents loaded from a laptop are already there for the server |
| An AWS account | – | this guide uses a new **Free plan** account |

Check FieldSat's Copernicus credentials on your PC first: `cd fieldsat; uv run fieldsat --transport http --port 8001`
(without `--demo`), then call its tools (`docs/evaluation.md` section 4.2). It costs nothing: FieldSat only calls
Copernicus and Open-Meteo.

## 1. Prepare the AWS account

1. **MFA on the root user:** account name (top right) → **Security credentials** → **Assign MFA device** →
   Authenticator app.
2. **Budget alert:** search **Budgets** → **Create budget** → template **Monthly cost budget**, e.g. 10 USD, your
   email. AWS emails at 85% and 100% of actual cost and at 100% of forecast.
3. **Region:** a new Free plan account is assigned a region and the console shows no region menu. This account
   got **Asia Pacific (Sydney) `ap-southeast-2`**. Check it in the EC2 address bar (`region=ap-southeast-2`) and create
   everything in that one region: resources in another region are not shown.

An IAM user for daily work is good practice. The new IAM console offered no console-access option for it, so this
single-owner, short-lived account uses the root user protected by MFA. In a team, use IAM users or IAM Identity
Center.

## 2. Key pair (SSH login)

EC2 → **Network & Security** → **Key Pairs** → **Create key pair**: name `agrivibe-key`, type **RSA**, format **.pem**.
The browser downloads `agrivibe-key.pem` once. Keep it in `C:\Users\<you>\.ssh\`, never in the repository.

Make the key readable only by you, or `ssh` refuses it (`UNPROTECTED PRIVATE KEY FILE`):

```powershell
icacls "$env:USERPROFILE\.ssh\agrivibe-key.pem" /inheritance:r
icacls "$env:USERPROFILE\.ssh\agrivibe-key.pem" /grant:r "$($env:USERNAME):(R)"
```

## 3. Security group (the firewall)

EC2 → **Security Groups** → **Create security group**: name `agrivibe-sg`, default VPC.

| Inbound rule | Port | Source | Why |
|---|---|---|---|
| SSH | 22 | **My IP** (`x.x.x.x/32`) | administration from your PC only |
| Custom TCP | 7860 | Anywhere-IPv4 (`0.0.0.0/0`) | the Gradio frontend, the public URL |

Outbound: leave the default (all), because the server calls OpenAI, Pinecone, Langfuse, Copernicus, Open-Meteo,
GitHub and Docker Hub. There is **no rule for 8000 (backend) or 8001 (FieldSat)**, and `compose.yaml` does not publish
those ports either: two separate locks. Never open 22 to `0.0.0.0/0`.

A home IP can change (router restart). If SSH later times out, edit the SSH rule and choose **My IP** again.

## 4. Launch the server

EC2 → **Instances** → **Launch instances**:

| Setting | Value | Why |
|---|---|---|
| Name | `agrivibe-server` | |
| AMI | **Ubuntu Server 26.04 LTS**, 64-bit (x86) | current LTS offered first; Docker installs from Ubuntu's own packages |
| Instance type | **`c7i-flex.large`** (2 vCPU, 4 GB) | Free plan eligible; three Python images need about 4 GB to build. `m7i-flex.large` (8 GB) also works; avoid `t3.micro` (1 GB) |
| Key pair | `agrivibe-key` | |
| Network | **Auto-assign public IP: Enable**; **Select existing security group** → `agrivibe-sg` | don't let the wizard create `launch-wizard-1`, which opens SSH to everyone |
| Storage | **30 GiB gp3** | 8 GiB is too small for the images; 30 GiB is within the Free plan |

Wait for **Running** and the status checks to pass (2–5 minutes; press refresh, the page does not update itself).
Copy the **Public IPv4 address**.

**Don't Stop the instance while the deployment is in use:** after Stop/Start it gets a new public IP and the
submitted URL breaks. Reboot keeps the IP.

## 5. Connect

```powershell
ssh -i "$env:USERPROFILE\.ssh\agrivibe-key.pem" ubuntu@<server-public-ip>
```

Answer `yes` the first time. The prompt `ubuntu@ip-...:~$` means the next commands run on the server; `exit` leaves.

## 6. Install Docker, Compose and Git

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker ubuntu     # run docker without sudo
exit                               # log out and in again so the group applies
```

```bash
docker --version                   # this deployment: Docker 29.1.3
docker compose version             # Docker Compose 2.40.3
docker run --rm hello-world        # prints "Hello from Docker!"
```

## 7. Get the code

```bash
git clone https://github.com/isuriapsara2020/agrivibes.git
cd agrivibes
git log --oneline -1               # should match the latest merge on GitHub's main
```

## 8. Create the `.env` (secrets live only here)

`compose.yaml` reads `./.env` for all three services. It is git-ignored, so it can't be committed from the server.

**Option A (used here): copy your working local files.** From a second PowerShell terminal on your PC, in the repo
folder:

```powershell
scp -i "$env:USERPROFILE\.ssh\agrivibe-key.pem" backend\.env ubuntu@<server-public-ip>:/home/ubuntu/backend.env
scp -i "$env:USERPROFILE\.ssh\agrivibe-key.pem" fieldsat\.env ubuntu@<server-public-ip>:/home/ubuntu/fieldsat.env
```

Then on the server, in `~/agrivibes`:

```bash
{ cat ~/backend.env; echo; cat ~/fieldsat.env; echo; } | sed -e 's/^[[:space:]]*//' -e 's/\r$//' > .env
printf 'MODERATION=true\nLANGUAGE_LAYER=true\nFRONTEND_PORT=7860\n' >> .env
chmod 600 .env
rm ~/backend.env ~/fieldsat.env
```

- The `echo`s keep the last line of one file from merging with the first line of the next.
- `sed` removes leading spaces (the local `backend/.env` had them before its Langfuse lines; Python's dotenv ignores
  them, Compose may not) and Windows line endings, which would otherwise become part of a key.
- `chmod 600`: only the `ubuntu` user can read it.

**Option B: from the template.** `cp .env.example .env`, then `nano .env` and fill in every key.

Check the names, never the values, and that git ignores the file:

```bash
grep -oE '^[A-Z_]+=' .env          # 10 names: OPENAI_API_KEY, PINECONE_API_KEY, LANGFUSE_PUBLIC_KEY,
                                   # LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL, COPERNICUS_CLIENT_ID,
                                   # COPERNICUS_CLIENT_SECRET, MODERATION, LANGUAGE_LAYER, FRONTEND_PORT
git status --short                 # prints nothing
```

`FIELDSAT_URL` and `LANGFUSE_ENVIRONMENT=production` are set by `compose.yaml` itself (its `environment:` entries
override `.env`), so they don't belong in `.env`.

## 9. Build and start

```bash
docker compose up -d --build       # first build about 5-10 minutes
docker compose ps                  # all three "Up ... (healthy)"
```

Compose starts FieldSat, then the backend once FieldSat is healthy, then the frontend once the backend is healthy.
`docker compose ps` should show `0.0.0.0:7860->7860/tcp` for the frontend and only `8000/tcp` / `8001/tcp` (not
published) for the backend and FieldSat.

## 10. Check the deployment

| Check | Command or action | Expected (12 Dec 2026) |
|---|---|---|
| Frontend public | from your PC: open `http://<ip>:7860` | page loads (HTTP 200 in 0.8 s) |
| Backend and FieldSat private | from your PC: `curl.exe -m 6 http://<ip>:8000/health` and `:8001` | no answer |
| FieldSat live | `docker compose exec fieldsat python -c "..."` calling `list_fields` and `get_weather_context` (script in `docs/evaluation.md` 4.2) | 4 real fields, no `SL-PADDY-*-FAIL` test fields; today's rain (94.3 mm / 7 days) |
| Production tracing | `docker compose exec backend printenv LANGFUSE_ENVIRONMENT` | `production` |
| Clean startup | `docker compose logs backend \| grep -iE "startup complete\|error\|traceback"` | `Application startup complete`, no errors |
| End to end | ask "How long does Bg 352 take from sowing to harvest?" | Knowledge agent only, cited answer; a trace in Langfuse (environment filter: production) |

Note: FieldSat in Docker starts through `fieldsat/src/fieldsat/asgi.py`, which always builds the live server. The
`data source: live providers` log line exists only when FieldSat is started with `uv run fieldsat`, so it is not
printed here; a healthy container plus the tool call above is the proof.

## 11. Production settings (spec Part C)

| Requirement | How it is met |
|---|---|
| No auto-reload | the backend image runs `uvicorn agrivibe.main:app --workers 1` (no `--reload`); FieldSat runs `uvicorn fieldsat.asgi:app`; the frontend runs `python app.py` |
| `LANGFUSE_ENVIRONMENT=production` | set in `compose.yaml`, checked in section 10 |
| Timeout of at least 180 s | no reverse proxy or load balancer; the frontend waits up to 180 s for a `/chat` reply (`AGRIVIBE_TIMEOUT: "180"` in `compose.yaml`) |
| One backend worker | conversation memory is in-process (`InMemorySaver`), so a second worker would not see the first one's threads |
| Containers | non-root user, health checks, `restart: unless-stopped` (they come back after a reboot) |
| Secrets | only in the server's `.env` (mode 600) and GitHub Actions secrets; none in the repository or the images |

## 12. Operating it

```bash
docker compose logs -f backend          # follow the backend log (Ctrl+C to stop following)
docker compose restart backend          # restart one service (forgets conversations: memory is in-process)
git pull && docker compose up -d --build   # deploy the latest main after a merge
```

**When a service goes down** (also the two deployed failure scenarios, D15 and D16 in `docs/evaluation.md` 4.3):

| Down | What the farmer sees |
|---|---|
| FieldSat (`docker compose stop fieldsat`, run inside `~/agrivibes`, otherwise "no configuration file provided") | the backend keeps running; the Farm Context and Weather agents report "This agent failed and returned nothing (Client failed to connect: … name resolution)", because the stopped container's name no longer resolves on the Docker network; the panel shows "No data", findings are empty and the answer says the data is unavailable, with no numbers (D16). Knowledge questions still work. `docker compose start fieldsat` brings it back; the backend opens a new FieldSat session on every tool call, so it needs no restart |
| Backend | the frontend stays up and says "AgriVibe's advisory service is not reachable right now." (`frontend/api/client.py`) |
| An unregistered field | in D15 the orchestrator checked `list_fields` first, said "I cannot find field SL-PADDY-GALLE", listed the 4 real fields and asked which one, so no specialist ran. If a specialist is ever called with such a field, FieldSat returns `FIELD_NOT_REGISTERED: Field "..." is not registered (404)` and the agents say so without inventing data |

*Not needed here* (the documents were already in Pinecone): to load documents into a new index, the backend is not
public, so call it from the server on its Docker network address:

```bash
BACKEND_IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' agrivibes-backend-1)
curl -X POST "http://$BACKEND_IP:8000/documents" -F "file=@backend/samples/paddy_cultivation_guide.pdf" -F "category=cultivation_guide"
```

## 13. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ssh`: connection timed out | your IP changed | security group → SSH rule → **My IP** |
| Every chat: "No answer this time … (HTTP 500)"; trace: `403 model_not_found … does not have access to model` | the OpenAI project no longer allows that model (happened on 16 Dec, `evaluation.md` 5.26) | list the allowed models with the key (`GET /v1/models`), set `CHAT_MODEL` and `TRANSLATION_MODEL` in the server `.env` (e.g. `openai:gpt-6-luna`), then `docker compose up -d --force-recreate --no-deps backend` |
| `ssh`: UNPROTECTED PRIVATE KEY FILE | key readable by others | the two `icacls` commands (section 2) |
| `permission denied ... docker.sock` | group change not applied | `exit` and log in again |
| build killed / very slow | not enough memory | a 4 GB+ instance type (section 4) |
| FieldSat unhealthy, `COPERNICUS_CLIENT_ID and COPERNICUS_CLIENT_SECRET are required` | names missing in `.env` | section 8 check; `docker compose up -d` |
| no traces in Langfuse | Langfuse names missing or wrong in `.env` | section 8 check; `docker compose up -d` |
| answers fail with HTTP 500 | OpenAI key has no credits | ask the key owner (here: the course admins) |
| page unreachable after a Stop/Start | new public IP | use the new IP; avoid Stop |

## 14. Cost control and teardown

- **OpenAI:** the key belongs to the course's OpenAI organisation, so its spending limit is set and managed by the
  course admins. Per question, the baseline guardrails `MAX_MODEL_CALLS` and `MAX_TOOL_CALLS` cap the model and tool
  calls. Measured: a knowledge question is about 4k tokens, $0.001.
- **AWS:** the budget alert (section 1). The server and disk are paid from the Free plan credits.
- **Others:** Pinecone, Langfuse and Copernicus are on free plans; Open-Meteo is free.
- **Teardown after the viva:**
  1. EC2 → **Instances** → `agrivibe-server` → **Instance state** → **Terminate** (deletes the server and its 30 GiB disk).
  2. Delete the security group `agrivibe-sg` and the key pair `agrivibe-key` (and `agrivibe-key.pem` on the PC).
  3. Check **Billing** a day later that no EC2 cost continues; keep or delete the budget.
  4. Delete the attack chunk `fertiliser-note-attack-0bab6c-0` from Pinecone (kept until the demo video).

## 15. Evidence (`docs/evidence/`)

| File | Shows |
|---|---|
| `C-env-names.png` | the server `.env` holds the 10 setting names (values never shown) |
| `C-compose-ps.png` | three containers healthy; only 7860 published |
| `C-fieldsat-live.png` | FieldSat on live data: 4 real fields, today's rain |
| `D-first-chat.png` | the first deployed question: Knowledge agent, cited answer |
| `D-first-trace.png` | its Langfuse trace: the guardrails in order, `language_layer:on`, `guardrails:on` |
