"""Build + execute notebooks/milestone1_facts.ipynb. Usage: python build_m1.py <repo_root>"""
import sys
from pathlib import Path

import nbformat as nbf
from nbclient import NotebookClient

root = Path(sys.argv[1])
out = root / "notebooks" / "milestone1_facts.ipynb"
out.parent.mkdir(exist_ok=True)
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# LogPulse – Milestone 1: Setup & Exploration
**Bosch BGSW AI Hackathon · Day 1 · Problem: LogPulse – Predictive Incident Intelligence**

Milestone 1 asks us to: **load and explore the dataset · understand log format and structure · identify key services, events and metrics.**
The Day 1 checkpoint asks: *how did you explore the logs, what key patterns did you find, what early signals indicate risk?*

**Data:** the six LogHub archives Bosch gave us (`D:\\data-bosch\\BGSW`), read **straight from the .zip / .tar.gz as a stream** (nothing unpacked; Windows alone is 26 GB).
Six system types: distributed storage (HDFS), supercomputer (BGL), operating system (Windows), mobile app (HealthApp), server (OpenSSH), desktop proxy (Proxifier).

**Slice used in this notebook (so it runs in a few minutes on a laptop):** the small files in full; the four big files from their first 300,000 lines (the start of each file, in time order). The pipeline processes the full files.

**Method fixes compared with our first draft notebook:** real BGSW data (not 2k samples downloaded from GitHub) · Drain3 templates (not a regex fallback) · duplicate lines **kept** (a burst of identical lines *is* the signal) · every row keeps its **raw line number** (evidence points back to the file) · **chronological** train/val/test split · streaming, never a whole file in memory.
""")

code(r'''
import sys, time, pathlib
ROOT = next(p for p in [pathlib.Path.cwd(), *pathlib.Path.cwd().parents] if (p / "logpulse").is_dir())
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from logpulse.common import config
from logpulse.ingest.explore import load_slice, CATEGORY_PATTERNS

pd.set_option("display.width", 220); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 90)

SYSTEM = {"openssh": "Server (OpenSSH)", "bgl": "Supercomputer (Blue Gene/L)", "healthapp": "Mobile app (Android)",
          "proxifier": "Desktop proxy client", "hdfs": "Distributed storage (Hadoop HDFS)", "windows": "Operating system (Windows CBS)"}
CAP = {"openssh": 300_000, "bgl": 300_000, "healthapp": None, "proxifier": None, "hdfs": 300_000, "windows": 300_000}
ORDER = ["openssh", "bgl", "healthapp", "proxifier", "hdfs", "windows"]

S, t_all = {}, time.perf_counter()
for ds in ORDER:
    S[ds] = load_slice(ds, max_lines=CAP[ds])
    st = S[ds].stats
    print(f"{ds:<10} {st['lines_read']:>9,} lines in {st['seconds']:5.1f}s ({st['lines_per_sec']:>9,.0f} lines/s) -> {st['templates']:,} templates")
print(f"all six datasets loaded in {time.perf_counter() - t_all:.0f}s")
''')

md("## 1. Ingest & explore: what data we have")
code(r'''
rows = []
for ds in ORDER:
    s, src = S[ds], config.DATASETS[ds]
    ts = s.events["ts"]
    rows.append({"dataset": ds, "system type": SYSTEM[ds], "archive": src.archive,
                 "archive MB": round(src.path.stat().st_size / 2**20, 1),
                 "labels": "per block" if ds == "hdfs" else ("per line" if ds == "bgl" else "none"),
                 "lines analysed": s.stats["lines_read"], "slice": s.stats["slice"],
                 "from": ts.min(), "to": ts.max(), "time span": ts.max() - ts.min()})
inventory = pd.DataFrame(rows).set_index("dataset")
inventory
''')
md("""
Notes: `Windows.tar.gz` is a partial download (1.0 of ~1.7 GB); it still holds 67.8M readable lines, far more than the 2M our plan uses.
OpenSSH and Proxifier timestamps have **no year** in the log; we assume 2000 and say so (OpenSSH also rolls Dec → Jan into the next year).
HealthApp drops the zero padding after New Year (`201811-0:0:0:190` = 2018-01-01 00:00:00.190); the adapter accepts both forms.
""")

md("## 2. Parse & structure: raw line → structured fields")
md("""
Each dataset has a fixed **header** written by its logging library (time, component, level…). An adapter cuts the header off; the free-text **message** is never parsed by hand-written rules:
**Drain3** groups messages into **templates (event types)** by masking changing values (`<NUM>`, `<IP>`, `blk_…`) and clustering the rest.
In the agent design, the **Parser agent** proposes the header layout and tests it; these built-in layouts are its fallback (no LLM key yet).
""")
code(r'''
for ds in ORDER:
    raw, fields = S[ds].examples[0]
    shown = {k: (v[:70] if isinstance(v, str) else v) for k, v in fields.items() if v is not None}
    print(f"--- {ds}\n RAW    : {raw[:160]}\n FIELDS : {shown}")
''')
code(r'''
quality = pd.DataFrame({ds: {
    "lines read": s.stats["lines_read"],
    "header split %": round(s.stats["header_split_pct"], 3),
    "timestamp parsed %": round(s.stats["ts_parse_pct"], 3),
    "unparsed lines": s.stats["unparsed"],
    "continuation lines": s.stats["continuation"],
    "templates (event types)": s.stats["templates"],
    "lines / sec": int(s.stats["lines_per_sec"]),
    "year in log": "no (2000 assumed)" if s.stats["year_assumed"] else "yes",
} for ds, s in S.items()}).T
quality
''')

md("## 3. Key services, events and metrics")
md("### 3a. Key services (components) – overall and where the errors are")
code(r'''
for ds in ORDER:
    ev = S[ds].events
    vc = ev["component"].value_counts()
    top = ", ".join(f"{c} {n / len(ev):.0%}" for c, n in vc.head(4).items())
    err = ev.loc[ev["is_error"], "component"].value_counts().head(3)
    err_txt = ", ".join(f"{c} ({n:,})" for c, n in err.items()) or "-"
    print(f"{ds:<10} {len(vc):>5} components | busiest: {top}\n{'':<10} {'':>5}            | most error lines: {err_txt}")
''')
md("### 3b. Log levels (% of lines). `n/a` = the format has no level field, so we rely on keyword tags instead")
code(r'''
levels = pd.DataFrame({ds: S[ds].events["level"].value_counts(normalize=True).mul(100).round(2) for ds in ORDER}).fillna(0)
levels
''')
md("""
### 3c. Key events: keyword tags on each template
Tags (first match = the template's category): **error** (error, fail, exception, fatal…) · **security** (password, auth, invalid user, denied, break-in…) · **timeout** · **restart** (restart, reboot, shutdown, starting…) · **warning** · **performance** (slow, latency, lifetime, bytes).
Counted in **lines**. A line can carry more than one tag. The last two columns add the log level where the format has one.
""")
code(r'''
cat_rows = {}
for ds in ORDER:
    ev, tpl = S[ds].events, S[ds].templates
    row = {c: int(tpl.loc[tpl["tags"].map(lambda t: c in t), "count"].sum()) for c in CATEGORY_PATTERNS}
    row["error (level or keyword)"] = int(ev["is_error"].sum())
    row["warning (level or keyword)"] = int(ev["is_warn"].sum())
    cat_rows[ds] = row
pd.DataFrame(cat_rows).T
''')
md("### 3d. Most frequent event types and the risk-related ones")
code(r'''
for ds in ORDER:
    tpl = S[ds].templates
    share5 = tpl["count"].head(5).sum() / tpl["count"].sum()
    rare = int((tpl["count"] <= 5).sum())
    print(f"=== {ds}: {len(tpl):,} templates; top 5 cover {share5:.0%} of lines; {rare:,} rare templates (<=5 lines)")
    for _, r in tpl.head(5).iterrows():
        print(f"   {r['count']:>9,}  [{r['category']:<11}] {r['text'][:105]}")
    risky = tpl[tpl["category"].isin(["error", "security", "timeout"])].head(3)
    for _, r in risky.iterrows():
        print(f"   risk {r['count']:>5,}  [{r['category']:<11}] {r['text'][:105]}")
''')
md("""
### 3e. Metrics that really exist in the text
Bosch lists response time and CPU/memory "if available". We checked instead of assuming: count lines that mention them, and extract the numeric fields that do exist (Proxifier bytes and connection lifetime).
""")
code(r'''
for ds in ORDER:
    m = S[ds].events["message"]
    cpu = int(m.str.contains(r"\bcpu\b", case=False, regex=True).sum())
    mem = int(m.str.contains(r"\bmemory\b", case=False, regex=True).sum())
    rt = int(m.str.contains(r"response time|latency", case=False, regex=True).sum())
    print(f"{ds:<10} lines mentioning cpu: {cpu:>7,}   memory: {mem:>7,}   response time/latency: {rt:>6,}")

px = S["proxifier"].events["message"]
sent = px.str.extract(r"(\d+) bytes(?: \([^)]*\))? sent")[0].astype(float)
recv = px.str.extract(r"(\d+) bytes(?: \([^)]*\))? received")[0].astype(float)
life_raw = px.str.extract(r"lifetime (<1 sec|\d{2}:\d{2}(?::\d{2})?)")[0]
def to_seconds(x):
    if pd.isna(x): return np.nan
    if x.startswith("<"): return 0.5
    return sum(int(p) * 60 ** i for i, p in enumerate(reversed(x.split(":"))))
life = life_raw.map(to_seconds)
pd.DataFrame({"bytes sent": sent.describe(percentiles=[.5, .95]),
              "bytes received": recv.describe(percentiles=[.5, .95]),
              "connection lifetime (s)": life.describe(percentiles=[.5, .95])}).round(1)
''')

md("""
## 4. Baselines and trends
Lines are grouped into **time windows**; the window size is picked per dataset so the time span gives at most ~1,500 windows.
Baseline per window: volume, error lines, error rate, summarised with the **median and MAD** (robust to the very bursts we want to find).
""")
code(r'''
CANDIDATES = ["1min", "5min", "15min", "1h", "6h", "1D"]
def pick_window(span):
    for w in CANDIDATES:
        if span / pd.Timedelta(w) <= 1500:
            return w
    return "1D"

W, base_rows = {}, {}
for ds in ORDER:
    ev = S[ds].events.dropna(subset=["ts"])
    w = pick_window(ev["ts"].max() - ev["ts"].min())
    g = ev.set_index("ts").resample(w)
    win = pd.DataFrame({"lines": g.size(), "errors": g["is_error"].sum(), "warns": g["is_warn"].sum()})
    win["error_rate"] = win["errors"] / win["lines"].where(win["lines"] > 0)
    if ds in ("bgl", "hdfs"):
        win["labelled_anomalous_lines"] = g["label"].sum()
    W[ds] = (w, win)
    nz = win[win["lines"] > 0]
    base_rows[ds] = {"window": w, "windows": len(win), "empty windows": int((win["lines"] == 0).sum()),
                     "median lines/window": nz["lines"].median(),
                     "MAD lines": (nz["lines"] - nz["lines"].median()).abs().median(),
                     "p95 lines/window": nz["lines"].quantile(.95),
                     "median error rate %": round(100 * nz["error_rate"].median(), 2),
                     "p95 error rate %": round(100 * nz["error_rate"].quantile(.95), 2)}
pd.DataFrame(base_rows).T
''')
code(r'''
fig, axes = plt.subplots(len(ORDER), 1, figsize=(14, 2.9 * len(ORDER)), constrained_layout=True)
for ax, ds in zip(axes, ORDER):
    w, win = W[ds]
    ax.plot(win.index, win["lines"], lw=0.8, color="#4C72B0", label="lines per window")
    ax2 = ax.twinx()
    ax2.plot(win.index, win["errors"], lw=0.8, color="#DD8452", label="error lines per window")
    if "labelled_anomalous_lines" in win:
        bad = win.index[win["labelled_anomalous_lines"] > 0]
        ax.scatter(bad, win.loc[bad, "lines"], s=7, color="red", zorder=3, label="window holds a labelled anomaly")
    ax.set_title(f"{ds} – {SYSTEM[ds]} (window = {w})", loc="left", fontsize=10)
    ax.set_ylabel("lines"); ax2.set_ylabel("error lines")
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=8)
plt.show()
''')

md("""
## 5. Labelled vs unlabelled data
* **Labelled – BGL:** label on every line (first field `-` = normal, otherwise an alert type). **HDFS:** label per block (`anomaly_label.csv` inside `HDFS_v1.zip`), joined to every line by its block ID.
* **Unlabelled – Windows, HealthApp, OpenSSH, Proxifier:** no ground truth. We learn "normal" from the first 60% of time; in Milestone 2 we evaluate by injecting synthetic anomalies (error bursts, new event types, volume spikes) and report detection rate, always marked *synthetic*.
* **Split by time, never randomly:** train 60% (learn normal) → validation 20% (pick thresholds) → test 20% (report). A random split would leak the future into training. Labels are never used to build templates or set thresholds.
""")
code(r'''
def chrono_split(n):
    pos = np.arange(n)
    return np.where(pos < int(n * 0.6), "train", np.where(pos < int(n * 0.8), "val", "test"))

bgl = S["bgl"].events.sort_values("ts", kind="stable").copy()
print(f"BGL : {len(bgl):,} lines, {int(bgl['label'].sum()):,} alert lines ({bgl['label'].mean():.2%})")
print("      top alert types:", ", ".join(f"{k} {v:,}" for k, v in bgl["alert_type"].value_counts().head(5).items()))
h = S["hdfs"]
blocks = (h.events.dropna(subset=["session_id"]).groupby("session_id")
          .agg(first_seen=("ts", "min"), lines=("line_no", "size"), label=("label", "max")))
print(f"HDFS: {len(blocks):,} blocks seen in this slice, {int(blocks['label'].sum()):,} anomalous ({blocks['label'].mean():.2%}); "
      f"label file: {len(h.block_labels):,} blocks, {h.block_labels.mean():.2%} anomalous")

split_rows = []
bgl["split"] = chrono_split(len(bgl))
for sp, g in bgl.groupby("split", sort=False):
    split_rows.append({"dataset": "bgl", "unit": "line", "split": sp, "units": len(g), "anomalous": int(g["label"].sum()),
                       "anomaly %": round(100 * g["label"].mean(), 2), "from": g["ts"].min(), "to": g["ts"].max()})
blocks = blocks.sort_values("first_seen"); blocks["split"] = chrono_split(len(blocks))
for sp, g in blocks.groupby("split", sort=False):
    split_rows.append({"dataset": "hdfs", "unit": "block (session)", "split": sp, "units": len(g), "anomalous": int(g["label"].sum()),
                       "anomaly %": round(100 * g["label"].mean(), 2), "from": g["first_seen"].min(), "to": g["first_seen"].max()})
for ds in ["openssh", "healthapp", "proxifier", "windows"]:
    w, win = W[ds]; nz = win[win["lines"] > 0].copy(); nz["split"] = chrono_split(len(nz))
    for sp, g in nz.groupby("split", sort=False):
        split_rows.append({"dataset": ds, "unit": f"{w} window", "split": sp, "units": len(g), "anomalous": "no labels",
                           "anomaly %": "-", "from": g.index.min(), "to": g.index.max()})
pd.DataFrame(split_rows).set_index(["dataset", "split"])
''')

md("""
## 6. Early signals (preview for Milestone 2)
A first, simple risk signal: **error spikes**. For each dataset, learn the median and MAD of error lines per window on the train part, then flag later windows whose robust z-score is above 3.5.
For BGL and HDFS we can already check how many flagged windows hold a labelled anomaly. This is a **preview**, not the final evaluation (that comes with the full detectors in Milestone 2).
""")
code(r'''
sig_rows, spikes = [], {}
for ds in ORDER:
    w, win = W[ds]
    win = win[win["lines"] > 0].copy()
    n_train = int(len(win) * 0.6)
    train = win.iloc[:n_train]
    med = train["errors"].median()
    mad = (train["errors"] - med).abs().median()
    scale = 1.4826 * mad if mad > 0 else max(1.0, float(train["errors"].std() or 1.0))
    win["z"] = (win["errors"] - med) / scale
    flagged = win.iloc[n_train:][lambda d: d["z"] > 3.5]
    spikes[ds] = flagged.sort_values("z", ascending=False)
    row = {"window": w, "train windows": n_train, "later windows": len(win) - n_train,
           "error-spike windows": len(flagged)}
    if "labelled_anomalous_lines" in win:
        row["spikes holding a labelled anomaly"] = int((flagged["labelled_anomalous_lines"] > 0).sum())
    sig_rows.append(pd.Series(row, name=ds))
signals = pd.DataFrame(sig_rows)
signals
''')
code(r'''
# Evidence for the biggest spike per dataset: what errors, and which raw lines to open
for ds in ORDER:
    top = spikes[ds].head(1)
    if top.empty:
        print(f"{ds:<10} no error spike above z=3.5 after the train period"); continue
    start, w = top.index[0], W[ds][0]
    ev = S[ds].events
    inwin = ev[(ev["ts"] >= start) & (ev["ts"] < start + pd.Timedelta(w))]
    texts = S[ds].templates.set_index("template_id")["text"]
    errs = inwin.loc[inwin["is_error"], "template_id"].value_counts().head(2)
    what = " | ".join(f"{n:,}x {texts[t][:70]}" for t, n in errs.items())
    print(f"{ds:<10} {start} ({w}): {int(top['errors'].iloc[0]):,} error lines, z={top['z'].iloc[0]:.1f}\n"
          f"{'':<10} {what}\n{'':<10} evidence: raw lines {int(inwin['line_no'].min()):,}-{int(inwin['line_no'].max()):,} of {config.DATASETS[ds].member}")
''')

md("""
## 7. What the agents do in Milestone 1
* **Orchestrator** – decides which datasets to run, in what order (small → large), and how to group lines (HDFS by block session, the rest by time window); a code check validates the plan. No LLM key yet → it uses its default plan.
* **Parser agent** – for each dataset: samples 200 lines spread over the first chunk, the LLM proposes the header layout as a fixed JSON form, code compiles it and **tests it on the whole first chunk** (≥99% must split), up to 3 tries with the failing lines fed back, otherwise the built-in layout. The accepted layout is saved and reused, so reruns are identical. Later it also names templates (e.g. "SSH failed password"), checked by code.
* Principle: **agents decide, tools compute, code gates.** Every number on this page was computed by code; no LLM produced a number.
* Status: this notebook ran the Parser agent's **fallback path** (built-in layouts). The LangGraph Orchestrator → Parser run is the next build step; Milestone 2 adds the Log Analysis and Critic agents.
""")

md("## 8. Summary – Milestone 1 facts per dataset")
code(r'''
summary = pd.DataFrame({ds: {
    "system": SYSTEM[ds], "labels": inventory.loc[ds, "labels"], "lines analysed": S[ds].stats["lines_read"],
    "time span": inventory.loc[ds, "time span"], "header split %": round(S[ds].stats["header_split_pct"], 2),
    "event types": S[ds].stats["templates"], "busiest component": S[ds].events["component"].value_counts().index[0],
    "error lines %": round(100 * S[ds].events["is_error"].mean(), 2),
    "window": W[ds][0], "error-spike windows": int(signals.loc[ds, "error-spike windows"]),
} for ds in ORDER}).T
summary
''')

nb = nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}})
NotebookClient(nb, timeout=900, kernel_name="python3", resources={"metadata": {"path": str(out.parent)}}).execute()
nbf.write(nb, out)
print("wrote", out)
