# Terminal demo + Docker: cheat sheet

## 1. Run log lines from the VS Code terminal

Open the terminal in VS Code (Ctrl+`), make sure you are in `D:\bosch\logpulse`, then:

| What the judge asks | Command |
|---|---|
| "Show it on real lines" | `.venv\Scripts\python -m logpulse.cli lines --sample bgl` |
| "Random lines, not a prepared alert" | `.venv\Scripts\python -m logpulse.cli lines --sample openssh --anywhere` |
| "Pick 10 random lines from a file" | `.venv\Scripts\python -m logpulse.cli lines --file docs\samples\hdfs.log --pick 10` |
| "Here is one line, what is it?" | `.venv\Scripts\python -m logpulse.cli lines --text "Dec 10 06:55:46 LabSZ sshd[24200]: Invalid user webmaster from 173.234.31.186"` |
| "Let me paste some lines" | `.venv\Scripts\python -m logpulse.cli lines` then paste, then **Ctrl+Z, Enter** |
| "Show me the lines first" | add `--show` |
| "Same lines again" | add `--seed 3` (same seed = same lines) |

`--sample` works for `openssh`, `bgl`, `hdfs`, `proxifier`, `healthapp`, `windows` (HDFS takes ~10 s: it reads an
11-million-line archive). `docs\samples\<system>.log` holds 200 real lines per system for picking random lines.
The system is auto-detected from the header layout; add `--system bgl` to force it.

### How to read the output (say it in this order)

1. **Milestone 1 · Read:** "10 of 10 lines fit the BGL header layout": we tried all 6 adapters, the best fit wins.
   **System profile:** what the pipeline learned from the whole log (lines, time span, event types).
   **Parser:** each line split into time / level / component, the message masked (numbers, IDs, IPs) and matched to a
   frozen Drain3 event type. A "NEW" event type = never seen in training.
2. **Milestone 2 · Log analysis:** verdict (normal / worth a look / anomaly), how rare each event type is in the whole
   log, and whether the lines fall inside an alert the detectors raised (D1 new event, D2 unusual mix, D3 spike,
   D5 IsolationForest, LGBM LightGBM). **Why it fired:** SHAP = which features pushed the model's score up;
   counterfactual = set the top one back to normal: does the alert go away?
3. **Milestone 3 · Correlation:** "A precedes and predicts B: 2 min later, 4.6x more often than chance" = Granger
   test (p < 0.01) + lift >= 1.5 on the 168 hours *before* the lines. Never "causes".
   **Prediction:** risk band (High/Medium/Low) at the time of the last line. **Forecasting:** what to watch for next,
   then checked against the real log after these lines ("came true" / "did not happen").
4. **Milestone 4 · Advisor:** the runbook that matches (BM25 search) and its actions with impact and risk.
   Nothing runs until a person approves.

Every number comes from code; no LLM is used in this command.

### What can go wrong, and what to say

| You see | Meaning |
|---|---|
| "none of our 6 log formats fits these lines" | not one of our 6 systems (e.g. an Apache log). We say so and stop instead of guessing. |
| "NEW" event types | message never seen in training: one of the signals for D1 |
| "No alert was raised at this time" | the lines are normal for that system; correct answer for random quiet lines |
| "Fewer than 2 known event types": nothing to test | correlation needs two different event types with times |
| "unsupervised risk (NOT validated)" | systems without labels: risk is a trend, only BGL is validated on real labels |
| year 2000 on an SSH line | the SSH log has no year in its lines; we use the log's own year |

Before the demo, run it once so the archives are warm:
`.venv\Scripts\python -m logpulse.cli lines --sample bgl --seed 3`

## 2. Docker: what to say

**One line:** "The whole website and API are packaged as one Docker image, so anyone can run exactly what we ran
with one command, the same Python, the same pinned versions, the same data."

**Are we deployed?** No public deployment. It runs on our laptop and listens only on `127.0.0.1` (logs never leave the
machine). Docker is what makes it deployable: the same image runs on any server or cloud VM; we have not done that.

**What is inside** (`Dockerfile`, `docker-compose.yml`):

| Part | What it does |
|---|---|
| Stage 1 `node:20-alpine` | builds the React website into static files |
| Stage 2 `python:3.12-slim` | installs `requirements.lock` (exact versions), copies our code and the built website; no Node in the final image |
| `docker-compose.yml` | one service `logpulse`, port `127.0.0.1:8010`, healthcheck on `/api/health`, `restart: unless-stopped` |
| Volumes | `data/` and `artifacts/` mounted **read-only** (code in the image, data outside it); raw archives at `/raw`; chats in a named volume so they survive restarts |
| Safety | runs as a normal user (not root); `.dockerignore` keeps `.env` (keys) out of the image |

**Run it** (Docker Engine runs inside WSL Ubuntu, stored on D:):
```bash
wsl -d Ubuntu-24.04
cd /mnt/d/bosch/logpulse
docker compose up -d --build      # build + start
docker compose ps                 # should say "healthy"
docker compose logs --tail 20     # what it printed
docker compose down               # stop
```
Then open http://localhost:8010 (use `LOGPULSE_PORT=8020 docker compose up -d` if 8010 is busy).

**Likely questions**

| Question | Answer |
|---|---|
| Why Docker? | reproducible: same OS, Python, pinned packages; one command to run; no "works on my machine" |
| Why 1.6 GB? | the data-science stack (pandas, LightGBM, SHAP, statsmodels, LangGraph); the data is not inside |
| Where is the LLM? | inside Docker the chat runs on the rules path; it uses Ollama only if `OLLAMA_HOST` points to an Ollama that listens on the network. Same answers either way, the LLM only words them |
| Did Docker find a bug? | yes: `statsmodels` was missing from the lock file, so in the container the Granger test silently failed and the evidence graph was empty; we pinned it and re-tested |
| Can it scale? | the API is read-only over Parquet with DuckDB, so you can run several copies behind a load balancer; the pipeline (single writer) stays one job |
