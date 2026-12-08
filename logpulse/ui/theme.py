"""Look of the dashboard: the "Pulli" design system from the team's OpenPath app.

Flat fills, no gradients, status as words with one colour each, Geist (OFL licence, logpulse/ui/static).
Colours sit in .streamlit/config.toml too; keep the two in step.
"""
from __future__ import annotations

import base64
import html
import math

import streamlit as st

# Kanchipuram silk colour names (OpenPath docs/DESIGN.md), light theme.
MAYIL, MAYIL_TINT = "#0e5e6f", "#d9ecef"            # chosen, live, agents
ARAKKU, ARAKKU_TINT = "#9b2335", "#f7e3e5"          # failed, High
MAMB_INK, MAMB_TINT = "#7f5300", "#fbefd2"          # needs attention, Medium, a human
ILAI, ILAI_TINT = "#2f6b2f", "#e1efdf"              # good, Low, code gates
MAI, MUTED, NO = "#18212b", "#4f5d63", "#5d6a6f"
SUNNAMBU, MAAVU, TINT, LINE = "#f3f5f4", "#faf9f6", "#e8eff0", "#c3cfd1"

# Graphviz: agents mayil-tint, tools white, gates ilai-tint, a human mambazham-tint, data tint.
GV_AGENT, GV_TOOL, GV_GATE, GV_HUMAN, GV_DATA, GV_ALERT = MAYIL_TINT, MAAVU, ILAI_TINT, MAMB_TINT, TINT, ARAKKU_TINT
GV_STYLE = (f'bgcolor="transparent"; node [shape=box, style="rounded,filled", color="{LINE}", fontcolor="{MAI}", '
            f'fontname=Helvetica, fontsize=10]; edge [color="{MUTED}", fontcolor="{MUTED}", fontname=Helvetica, fontsize=9];')
GV_LEGEND = "Teal = agents (decide) · white = tools and ML models (compute) · green = code gates (check) · sand = a human"

BAND_MD = {"Incident now": ":red[**Incident now**]", "High": ":red[**High**]", "Medium": ":orange[**Medium**]",
           "Low": ":green[**Low**]"}
BAND_CLS = {"Incident now": "w-bad", "High": "w-bad", "Medium": "w-warn", "Low": "w-good"}
# Plain words for a business reader (simple view). Technical names stay in the technical view.
NAME = {"bgl": ("BGL", "supercomputer"), "hdfs": ("HDFS", "storage cluster"), "openssh": ("OpenSSH", "login server"),
        "proxifier": ("Proxifier", "network proxy"), "healthapp": ("HealthApp", "health app backend"),
        "windows": ("Windows", "Windows servers")}
PLAIN_BAND = {"Incident now": "Incident now", "High": "High risk", "Medium": "Some risk", "Low": "Normal", "n/a": "No forecast"}
BAND_CLS.update({"n/a": "muted"})
KIND_MD = {"agent": ":blue[**agent**]", "tool": ":gray[**tool**]", "gate": ":green[**gate**]", "human": ":orange[**human**]"}

CSS = f"""
<style>
:root {{ --mayil:{MAYIL}; --mayil-tint:{MAYIL_TINT}; --arakku:{ARAKKU}; --arakku-tint:{ARAKKU_TINT};
  --mamb-ink:{MAMB_INK}; --mamb-tint:{MAMB_TINT}; --ilai:{ILAI}; --ilai-tint:{ILAI_TINT}; --mai:{MAI}; --muted:{MUTED};
  --sunnambu:{SUNNAMBU}; --maavu:{MAAVU}; --tint:{TINT}; --line:{LINE}; }}
/* frame: no sidebar, no gradient bar, narrow top */
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stDecoration"] {{ display:none !important; }}
header[data-testid="stHeader"] {{ background:transparent; height:2.25rem; }}
[data-testid="stMainBlockContainer"], .block-container {{ max-width:1240px; padding-top:1rem; padding-bottom:3rem; }}
/* top bar */
.st-key-topbar {{ background:var(--maavu); border-radius:12px; padding:14px 18px 6px 18px; gap:0.25rem; }}
.lp-brand {{ font-size:22px; font-weight:700; color:var(--mayil); letter-spacing:-0.01em; line-height:1.2; }}
.lp-brand span {{ color:var(--mai); font-weight:600; font-size:16px; }}
.lp-sub {{ color:var(--muted); font-size:14px; margin-top:2px; }}
.lp-status {{ color:var(--muted); font-size:13px; text-align:right; line-height:1.5; }}
.lp-status b {{ color:var(--mai); font-weight:600; }}
.dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--mayil); margin-right:6px; vertical-align:1px; }}
.dot.off {{ background:var(--muted); }}
/* tabs made from the page radio (Streamlit 1.68: label[data-testid=stRadioOption][data-selected]) */
.st-key-nav [role="radiogroup"] {{ gap:2px; flex-wrap:wrap; border-bottom:1px solid var(--line); width:100%; }}
.st-key-nav [data-testid="stRadioOption"] {{ margin:0; padding:10px 12px 9px 12px; min-height:44px; border-bottom:2px solid transparent; cursor:pointer; }}
.st-key-nav [data-testid="stRadioOption"] > div > div:first-child {{ display:none; }}
.st-key-nav [data-testid="stRadioOption"] p {{ color:var(--muted); font-size:14.5px; }}
.st-key-nav [data-testid="stRadioOption"][data-selected="true"] {{ border-bottom-color:var(--mayil); }}
.st-key-nav [data-testid="stRadioOption"][data-selected="true"] p {{ color:var(--mai); font-weight:700; }}
.st-key-nav [data-testid="stRadioOption"]:hover p {{ color:var(--mai); }}
.st-key-nav [data-testid="stRadioOption"]:has(input:focus-visible) {{ outline:2px solid var(--mayil); outline-offset:2px; }}
/* flat boxes: keyed containers named box_* */
[class*="st-key-box"] {{ background:var(--maavu); border-radius:12px; padding:16px; }}
[data-testid="stMetric"] {{ background:var(--maavu); border-radius:12px; padding:12px 16px; }}
[data-testid="stMetricLabel"] p {{ color:var(--muted); font-size:13px; }}
[data-testid="stMetricValue"] {{ font-variant-numeric:tabular-nums; }}
[data-testid="stExpander"] details {{ border:0; background:var(--maavu); border-radius:8px; }}
[data-testid="stCaptionContainer"] {{ color:var(--muted); }}
.stButton button, .stDownloadButton button {{ min-height:44px; border-radius:8px; }}
h1 {{ letter-spacing:-0.01em; }}
/* figure tiles, lists and feed, as in the OpenPath teacher overview */
.figs {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; }}
@media (max-width:760px) {{ .figs {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} }}
.fig {{ background:var(--maavu); border-radius:12px; padding:14px 16px; display:flex; flex-direction:column; gap:2px; }}
.fig b {{ font-size:28px; line-height:1.1; font-variant-numeric:tabular-nums; color:var(--mai); }}
.fig span {{ font-size:13px; color:var(--muted); }}
.fig.bad b {{ color:var(--arakku); }} .fig.warn b {{ color:var(--mamb-ink); }} .fig.good b {{ color:var(--ilai); }}
.rows {{ width:100%; border-collapse:collapse; font-size:14px; }}
.rows td, .rows th {{ padding:9px 6px; border-top:1px solid var(--tint); text-align:left; vertical-align:baseline; }}
.rows th {{ color:var(--muted); font-weight:600; font-size:12.5px; border-top:0; }}
.rows td.num {{ font-variant-numeric:tabular-nums; }}
.feed {{ list-style:none; margin:0; padding:0; display:flex; flex-direction:column; gap:8px; font-size:14px; }}
.feed li {{ display:flex; gap:10px; align-items:baseline; }}
.feed time {{ font-variant-numeric:tabular-nums; color:var(--muted); font-size:12px; min-width:92px; }}
.w-bad {{ color:var(--arakku); font-weight:650; }} .w-warn {{ color:var(--mamb-ink); font-weight:650; }}
.w-good {{ color:var(--ilai); font-weight:650; }} .w-live {{ color:var(--mayil); font-weight:650; }}
.muted {{ color:var(--muted); }} .small {{ font-size:12.5px; color:var(--muted); }}
.empty {{ display:flex; gap:14px; align-items:center; color:var(--muted); font-size:14px; padding:8px 0; }}
.headline {{ font-size:26px; font-weight:700; line-height:1.25; letter-spacing:-0.01em; margin:8px 0 2px 0; color:var(--mai); }}
.headline-sub {{ color:var(--muted); font-size:15px; }}
.cards {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; }}
@media (max-width:900px) {{ .cards {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} }}
.card {{ background:var(--maavu); border-radius:12px; padding:14px 16px; display:flex; flex-direction:column; gap:3px; }}
.card .name {{ font-weight:700; font-size:16px; }} .card .what {{ color:var(--muted); font-size:13px; }}
.card .state {{ font-size:20px; margin-top:6px; }} .card .line {{ font-size:14px; }} .card .how {{ font-size:12.5px; color:var(--muted); }}
.stepper {{ display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:8px; }}
@media (max-width:760px) {{ .stepper {{ grid-template-columns:minmax(0,1fr); }} }}
.step {{ background:var(--maavu); border-radius:10px; padding:10px 12px; font-size:13.5px; line-height:1.35; }}
.step b {{ display:block; font-size:12px; font-weight:650; color:var(--muted); margin-bottom:2px; }}
.step.done b {{ color:var(--ilai); }} .step.you {{ background:var(--mamb-tint); }} .step.you b {{ color:var(--mamb-ink); }}
.plain {{ font-size:15px; line-height:1.55; }} .plain ul {{ margin:4px 0 0 0; padding-left:20px; }} .plain li {{ margin:3px 0; }}
code {{ color:var(--mai) !important; background:var(--tint) !important; }}
@media (prefers-reduced-motion: reduce) {{ * {{ transition:none !important; animation:none !important; }} }}
</style>
"""


def apply() -> None:
    """Inject the stylesheet (style-only HTML takes no space on the page)."""
    st.html(CSS)


def esc(s) -> str:
    return html.escape(str(s))


def band_html(band: str) -> str:
    return f'<span class="{BAND_CLS.get(band, "muted")}">{esc(band)}</span>'


def figs(items: list[tuple[str, str, str]]) -> None:
    """Figure tiles: (value, label, tone) with tone in '', 'bad', 'warn', 'good'."""
    st.html('<div class="figs">' + "".join(
        f'<div class="fig {tone}"><b>{esc(v)}</b><span>{esc(lab)}</span></div>' for v, lab, tone in items) + "</div>")


def _kolam() -> str:
    """Empty-state mark: 8 dots on a 3x3 grid (centre empty) and one looping line around them."""
    pts = []
    for k in range(97):
        t = 2 * math.pi * k / 96
        r = 26 * math.cos(2 * t)
        pts.append(f"{30 + r * math.cos(t + math.pi / 4):.1f},{30 + r * math.sin(t + math.pi / 4):.1f}")
    dots = "".join(f'<circle cx="{x}" cy="{y}" r="2.6" fill="{MUTED}"/>'
                   for x in (12, 30, 48) for y in (12, 30, 48) if (x, y) != (30, 30))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="44" height="44" viewBox="0 0 60 60">{dots}'
           f'<polyline points="{" ".join(pts)}" fill="none" stroke="{MAYIL}" stroke-width="1.6"/></svg>')
    # st.html sanitises inline SVG away, so the mark goes in as an image
    return f'<img alt="" width="44" height="44" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">'


def empty(text: str) -> None:
    st.html(f'<div class="empty">{_kolam()}<span>{esc(text)}</span></div>')


def plain_band_html(band: str) -> str:
    return f'<span class="{BAND_CLS.get(band, "muted")}">{esc(PLAIN_BAND.get(band, band))}</span>'


def measured_plain(kind: str | None) -> str:
    k = str(kind or "")
    if "NOT validated" in k:
        return "Estimate: no past incidents to test it on"
    if "supervised" in k:
        return "Forecast tested on real past incidents"
    return "No time-based forecast for this system"


def plain_reason(reason: str) -> str:
    """Detector reason in plain words, e.g. 'D3: 602 error lines (z=3.5)' -> '602 error lines, far more than usual'."""
    import re
    out = []
    for part in str(reason).split(";"):
        part = part.strip()
        if part.startswith("D1:") and (m := re.search(r"(\d+) new event type", part)):
            out.append(f"{m.group(1)} kind{'' if m.group(1) == '1' else 's'} of message never seen before")
        elif part.startswith("D3:"):
            m = re.search(r"(\d+) error lines", part)
            n = re.search(r"(\d+) lines \(", part)
            if m and int(m.group(1)) > 0:
                out.append(f"{m.group(1)} error messages, far more than usual")
            elif n:
                out.append(f"{n.group(1)} messages, far more than usual")
        elif part.startswith("D2:"):
            out.append("an unusual mix of messages")
        elif part.startswith("D5:"):
            out.append("an unusual pattern")
        elif part.startswith("LGBM:"):
            out.append("looks like past incidents")
    seen = []
    for x in out:
        if x not in seen:
            seen.append(x)
    return ", ".join(seen[:2]) or str(reason)[:60]
