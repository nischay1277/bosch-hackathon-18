# RUN – copy-paste commands for the demo

Open VS Code, press **Ctrl+`** for the terminal, paste a block, press Enter. Every block starts by going to the
project folder, so it works from any open file (`orchestrator.py`, `llm.py`, …).

## 1. Raw log lines through Milestones 1 → 4 (about 5 s)

Real lines from a serious BGL alert (same lines every time):
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python -m logpulse.cli lines --sample bgl --seed 3
```

Random lines from anywhere in the SSH log:
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python -m logpulse.cli lines --sample openssh --anywhere --show
```

One line the judge gives you (replace the text inside the quotes):
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python -m logpulse.cli lines --text "Dec 10 06:55:46 LabSZ sshd[24200]: Invalid user webmaster from 173.234.31.186"
```

Several lines the judge gives you (replace the lines between `@'` and `'@`; keep `'@` at the very start of its line):
```powershell
cd D:\bosch\logpulse
@'
- 1130834937 2005.11.01 R76-M0-N0-C:J06-U01 2005-11-01-00.48.57.220206 R76-M0-N0-C:J06-U01 RAS KERNEL FATAL 0:afffffff 1:0fee9630 2:1eeeeeee 3:b1145000
- 1130834937 2005.11.01 R73-M0-NB-C:J03-U01 2005-11-01-00.48.57.775927 R73-M0-NB-C:J03-U01 RAS KERNEL INFO CE sym 9, at 0x10adbe60, mask 0x04
- 1130834942 2005.11.01 R55-M0-N9-C:J06-U11 2005-11-01-00.49.02.158537 R55-M0-N9-C:J06-U11 RAS KERNEL INFO 1 torus receiver y+ input pipe error(s) (dcr 0x02ee) detected and corrected
- 1130834942 2005.11.01 R76-M0-N0-C:J06-U01 2005-11-01-00.49.02.396677 R76-M0-N0-C:J06-U01 RAS KERNEL FATAL 4:00398800 5:00398820 6:012c44e0 7:012c4580
'@ | .venv\Scripts\python -m logpulse.cli lines
```

Ten random lines from a sample file (other systems: `bgl`, `openssh`, `healthapp`, `proxifier`, `windows`):
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python -m logpulse.cli lines --file docs\samples\hdfs.log --pick 10
```

Not a log at all (shows it refuses to guess):
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python -m logpulse.cli lines --text "hello this is not a log"
```

## 2. The Orchestrator and agents end to end (about 100 s)

Orchestrator → Parser agent → ingest → detectors → evaluation on one system, with a trace in `runs/`. The second line
puts the committed results back afterwards, so the website stays as it was.
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python -m logpulse.cli run --dataset proxifier; git checkout -- artifacts/proxifier data/processed/proxifier
```

## 3. Tests (about 50 s, 37 tests)
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python -m pytest -q tests
```

## 4. Start the website (two terminals; click **+** in the terminal panel for the second)

Terminal 1, the API:
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python -m logpulse.api.web
```
Terminal 2, the site, then open http://localhost:5173
```powershell
cd D:\bosch\logpulse\web
npm run dev
```
Or double-click `D:\bosch\logpulse-start.cmd` to start the API, the site and Docker in their own windows.

## How to read the output

- **Milestone 1:** which of the 6 formats the lines fit, the system profile, each line's event type ("NEW" = never seen in training).
- **Milestone 2:** verdict (normal / anomaly), the alert the lines fall in, and SHAP: why the detector fired.
- **Milestone 3:** "A precedes and predicts B" links (Granger p < 0.01 and lift ≥ 1.5), risk now, and forecasts checked against the real log.
- **Milestone 4:** the matching runbook and its actions; nothing runs until a person approves.

Every number comes from code; no LLM is used in `cli lines`. Full cheat sheet: [docs/DEMO-TERMINAL.md](docs/DEMO-TERMINAL.md).
