# Parser agent: detailed design

Goal: turn one raw log file into structured events (time, component, level, message, event type) **without hand-written rules per message**.
Split of work, as everywhere in LogPulse: **the LLM proposes, code compiles and tests, code decides.** Drain3 (code) groups messages into templates.

## 1. Three separate jobs (do not mix them up)

| Job | Done by | Data it sees |
|---|---|---|
| **Header layout**: where time / component / level end and the message starts | Parser agent: LLM proposes, code tests | 200 sampled lines to **propose**; the whole first chunk (up to 200,000 lines) to **test** |
| **Event types (templates)** | Drain3 (code, deterministic) | every line of the train period (first 60%), then matches the rest |
| **Template names + categories** | Keyword rules now (Milestone 1); LLM naming later | template texts only, never raw lines |

The 200 lines are only for job 1. Nothing is "learned" from them; templates come from millions of lines.

## 2. Why 200 lines are enough to propose a layout

- The header is written by the logging library from **one format string**, so every line of a file has the same header shape. Real files have 1 to 3 shapes (e.g. Windows continuation lines without a timestamp).
- If a header shape appears in a share *p* of lines, the chance that 200 random lines contain it at least once is `1 - (1 - p)^200`:

| Shape covers | Seen in 200 lines with probability |
|---|---|
| 5% of lines | 99.996% |
| 2% | 98.2% |
| 1% | 86.6% |
| 0.5% | 63.3% |

- So any shape above ~2% is almost surely seen. Rarer shapes may be missed in the proposal, which is why **the test runs on the whole first chunk, not on the 200 lines**: lines that fail the test are exactly the missed shapes, and up to 20 of them go back to the LLM on the next try. Anything still unsplit must be under 1% (the pass bar) and is kept as `UNPARSED`, not dropped.
- The 200 lines are **spread over the first chunk** (reservoir sampling, seed 42), not the first 200 lines of the file, because a file often starts with atypical startup messages.
- Cost: 200 lines is about 6–8k tokens per try; at most 3 tries × 6 datasets. More lines add tokens but almost no new header shapes; targeted failing lines on a retry are worth more than a bigger random sample.
- IPs and hostnames are masked before any line is sent to a hosted LLM (hard rule 8).
- 200 is a chosen budget, not a law. If the first-chunk test shows it misses shapes, raise it; the table above tells you what you buy.

## 3. Flow

```mermaid
flowchart TD
    A[Orchestrator hands over dataset] --> B{layout.json already saved?}
    B -- yes --> R[Reuse saved layout, no LLM call]
    B -- no --> C[Sample 200 lines spread over first chunk, mask IPs and hosts]
    C --> D{LLM available?}
    D -- no --> F[Built-in adapter]
    D -- yes --> E[LLM proposes LayoutSpec as JSON]
    E --> G[Code compiles spec into a header pattern]
    G --> H[Test on whole first chunk]
    H --> I{Pass rule met?}
    I -- yes --> S[Save layout.json, decided by llm]
    I -- no, tries left --> J[Send metrics and up to 20 failing lines]
    J --> E
    I -- no, 3 tries used --> F
    F --> K[Test built-in on the same chunk]
    K --> S2[Save layout.json, decided by builtin, flag if below 99 percent]
    R --> T[Drain3 learn on train 60 percent, freeze, match the rest]
    S --> T
    S2 --> T
    T --> U[Keyword tags per template now, LLM names later]
    U --> V[Per-chunk split rate watch during the full parse]
```

Plain-text version: reuse saved layout → else sample 200 → LLM proposes (or built-in if no LLM) → code compiles → test on the first chunk → pass: save · fail: retry with failing lines (≤3) → built-in fallback → Drain3 → tags → drift watch.

## 4. State (one LangGraph subgraph, checkpointed in SQLite)

| Field | Meaning |
|---|---|
| `dataset` | which system bundle |
| `sample` | 200 masked lines |
| `attempt` | 0–3 |
| `layout_spec` | last proposal (LayoutSpec) |
| `test_metrics` | split rate, timestamp parse rate, component count, continuation lines |
| `failures` | up to 20 failing lines (masked) for the next try |
| `decided_by` | `llm`, `builtin` or `saved` |

## 5. LayoutSpec: what the LLM must return (draft; frozen when implemented)

The LLM never writes a raw regex. It fills a fixed schema of header fields; code turns that into a pattern from known building blocks. This makes the LLM output testable and safe.

```json
{
  "fields": [
    {"kind": "literal", "text": "["},
    {"kind": "timestamp", "format": "%m.%d %H:%M:%S"},
    {"kind": "literal", "text": "] "},
    {"kind": "component", "until": " - "},
    {"kind": "message"}
  ],
  "year_in_timestamp": false
}
```
Allowed kinds: `literal`, `timestamp` (strptime format), `level`, `component`, `pid`, `word`, `skip`, `message` (always last). Session IDs (HDFS `blk_…`) and labels (BGL first field) are pulled by the dataset adapter, not guessed by the LLM.

## 6. Pass rule (all must hold on the first chunk)

| Check | Bar | Why |
|---|---|---|
| Lines split into header + message | ≥ 99% | the locked threshold |
| Timestamps that parse with the given format | ≥ 99% of split lines | a wrong format would break every time window |
| Distinct components | fewer than 5% of lines (OpenSSH has only `sshd`, so no lower bound) | a cut inside the message makes "components" unique per line |
| Non-empty message | ≥ 99% | a cut too far right swallows the message |
| Time going backwards | reported, not a fail | Windows jumps back late in the file; we report it |

Continuation lines (no header, right after a split line) are attached to the previous line and counted separately (Windows: 3,725 in the first 2M lines = 0.19%).

## 7. Decision (code gate)

- Pass → save `artifacts/<dataset>/layout.json` with the spec, metrics, attempt number and `decided_by: llm`.
- Fail with tries left → retry with the metrics and the failing lines.
- 3 fails, LLM off, timeout or invalid JSON (counts as a try) → built-in adapter, tested on the same chunk, saved with `decided_by: builtin`.
- If both pass, keep the higher split rate; on a tie keep the built-in (stable).
- If both fail → keep the better one, mark `parse_quality: low` in `profile.json`, keep unsplit lines as `UNPARSED`.
- **Reruns read `layout.json` and never call the LLM again**, so a rerun diffs to zero.

## 8. During the full parse: drift watch

Split rate is logged per 200k-line chunk. A chunk under 99% writes a drift event to the trace and `profile.json`. Milestone 1: flag only. Phase 2: re-invoke the agent with that chunk's failing lines.

## 9. Template names and categories

- **Now (Milestone 1, rules):** keyword tags on the template text → `templates.category`, first match wins: `error` (error, fail, exception, fatal, panic) · `security` (password, auth, invalid user, denied, refused) · `timeout` (timeout, timed out) · `restart` (restart, reboot, shutdown, starting, stopped, initializ) · `warning` (warn) · `performance` (slow, latency, lifetime, bytes) · else `other`. `named_by: rules`.
- **Later (LLM):** top templates in batches of 50 (template text only) → `{template_id, name (≤ 6 words), category from the fixed list}`. The code checks that the ID exists, the category is in the list and the name adds no numbers; anything else falls back to rules. `named_by: llm`.

## 10. Failure paths

| What fails | What happens |
|---|---|
| No LLM key / timeout / provider down | Built-in adapter; run continues |
| LLM returns invalid JSON or unknown field kind | Counts as a try; next try or built-in |
| Proposal passes 200 lines but fails the chunk | Retry with failing lines |
| Both layouts under 99% | Best one kept, flagged `parse_quality: low`, unsplit lines counted |
| Header format changes mid-file | Drift event per chunk |
| Process crash | SQLite checkpointer resumes the subgraph; finished Parquet parts are skipped |
