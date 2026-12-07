"""Run the detectors for one dataset, vote a severity, attach evidence, SHAP and a counterfactual.

Writes data/processed/<ds>/anomalies.parquet, evidence.parquet, detector_scores.parquet, explanations.json
and the frozen bundle artifacts/<ds>/detectors.pkl + thresholds.json.
Severity, labelled (HDFS, BGL): noisy-OR of the flagging detectors' validation precision; >=0.8 High, >=0.4 Medium.
Severity, unlabelled: High = 2+ detectors or an error spike (D3 z_error above its frozen limit); Medium = 1 detector;
Low = only D1 with a single new event type.
"""
from __future__ import annotations

import json
import pickle

import duckdb
import numpy as np
import pandas as pd

from logpulse.common import config, ids
from logpulse.common.schema import ANOMALIES_COLUMNS, EVIDENCE_COLUMNS
from logpulse.detect.detectors import REGISTRY
from logpulse.detect.features import load_features, unit_condition
from logpulse.ingest.archive import LineReader

TOP_K_EVIDENCE = 30      # anomalies that get full evidence (raw lines, templates, SHAP, counterfactual)


def default_detectors(dataset: str) -> list[str]:
    labelled = config.DATASETS[dataset].labelled
    return [n for n, cls in REGISTRY.items() if labelled or not cls.needs_labels]


def fit_detectors(units, X, names, log=print) -> dict:
    tr, va = units["split"].eq("train").to_numpy(), units["split"].eq("val").to_numpy()
    y = units["label"]
    fitted = {}
    for name in names:
        cls = REGISTRY[name]
        if cls.needs_labels:
            if y[tr].nunique() < 2 or y[va].nunique() < 2:
                log(f"  {name}: skipped (train or validation has only one class)")
                continue
            fitted[name] = cls().fit(X[tr], y[tr], X[va], y[va])
        else:
            fitted[name] = cls().fit(X[tr], None, X[va], None)
    return fitted


def score_all(fitted: dict, X: pd.DataFrame) -> pd.DataFrame:
    s = pd.DataFrame(index=X.index)
    for name, det in fitted.items():
        s[f"{name}_score"] = det.score(X).to_numpy()
        s[f"{name}_flag"] = s[f"{name}_score"] > det.threshold
    if "D3" in fitted:
        s["error_spike"] = (fitted["D3"].z(X)["z_error"] > fitted["D3"].threshold).to_numpy()
    else:
        s["error_spike"] = False
    return s


HIGH_CONF, MEDIUM_CONF = 0.8, 0.4


def severity_weights(scores: pd.DataFrame, units: pd.DataFrame, fitted: dict) -> dict:
    """Labelled data: weight = the detector's precision on the VALIDATION split (smoothed toward the anomaly base rate,
    so a detector that never fired on validation gets the base rate, not 0.5)."""
    va = units["split"].eq("val").to_numpy()
    y = units.loc[va, "label"].fillna(0).astype(int).to_numpy()
    base = float(y.mean()) if len(y) else 0.0
    w = {}
    for n in fitted:
        f = scores.loc[va, f"{n}_flag"].to_numpy()
        w[n] = round(float((y[f].sum() + base) / (f.sum() + 1)), 4)
    return w


def vote(scores: pd.DataFrame, X: pd.DataFrame, fitted: dict, weights: dict | None = None) -> pd.DataFrame:
    flags = [f"{n}_flag" for n in fitted]
    n_flags = scores[flags].sum(axis=1)
    sev = pd.Series(None, index=scores.index, dtype="object")
    if weights:
        # labelled: confidence = noisy-OR of the flagging detectors' validation precision
        miss = pd.Series(1.0, index=scores.index)
        for n in fitted:
            miss = miss * scores[f"{n}_flag"].map({True: 1 - weights[n], False: 1.0})
        conf = 1 - miss
        sev[(n_flags > 0)] = "Low"
        sev[(n_flags > 0) & (conf >= MEDIUM_CONF)] = "Medium"
        sev[(n_flags > 0) & (conf >= HIGH_CONF)] = "High"
        return pd.DataFrame({"severity": sev, "n_detectors": n_flags, "score": conf.round(4).where(n_flags > 0, 0.0)})
    # unlabelled: count votes (2+ detectors or an error spike = High)
    sev[n_flags == 1] = "Medium"
    if "D1_flag" in scores:
        sev[(n_flags == 1) & scores["D1_flag"] & (X["new_templates"] == 1)] = "Low"
    sev[(n_flags >= 2) | scores["error_spike"]] = "High"
    ratio = pd.concat([(scores[f"{n}_score"] / (det.threshold if det.threshold > 0 else 1.0)).where(scores[f"{n}_flag"], 0)
                       for n, det in fitted.items()], axis=1).max(axis=1)
    return pd.DataFrame({"severity": sev, "n_detectors": n_flags, "score": n_flags + ratio.clip(upper=10) / 10})


def _reason(row, x, fitted, z) -> str:
    parts = []
    if row.get("D3_flag") or row.get("error_spike"):
        parts.append(f"D3: {int(x['n_error'])} error lines (z={z['z_error']:.1f}), {int(x['n_lines'])} lines (z={z['z_lines']:.1f})")
    if row.get("D1_flag"):
        parts.append(f"D1: {int(x['new_templates'])} new event types")
    if row.get("D2_flag"):
        parts.append(f"D2: event-mix distance {row['D2_score']:.3f} (limit {fitted['D2'].threshold:.3f})")
    if row.get("D5_flag"):
        parts.append(f"D5: isolation score {row['D5_score']:.3f} (limit {fitted['D5'].threshold:.3f})")
    if row.get("LGBM_flag"):
        parts.append(f"LGBM: incident probability {row['LGBM_score']:.3f} (threshold {fitted['LGBM'].threshold:.3f})")
    return "; ".join(parts)


def _shap_top(det, X_rows: pd.DataFrame, k: int = 5) -> list[list[dict]]:
    import shap
    vals = shap.TreeExplainer(det.model).shap_values(X_rows[det.cols].to_numpy(dtype=np.float32))
    if isinstance(vals, list):
        vals = vals[-1]
    vals = np.asarray(vals)
    if vals.ndim == 3:
        vals = vals[:, :, -1]
    sign = -1 if det.name == "D5" else 1        # IsolationForest: lower output = more anomalous
    out = []
    for row in vals * sign:
        top = np.argsort(-row)[:k]
        out.append([{"feature": det.cols[i], "value": round(float(row[i]), 5)} for i in top])
    return out


def _counterfactual(det, x_row: pd.DataFrame, feature: str, train_median: float) -> dict:
    changed = x_row.copy()
    changed[feature] = train_median
    new = float(det.score(changed).iloc[0])
    return {"feature": feature, "from_value": round(float(x_row[feature].iloc[0]), 5), "to_value": round(train_median, 5),
            "flips_to_normal": bool(new <= det.threshold), "detector": det.name, "new_score": round(new, 5),
            "threshold": round(det.threshold, 5)}


def run_detection(dataset: str, detectors: list[str] | None = None, log=print) -> dict:
    out, art = config.processed_dir(dataset), config.artifacts_dir(dataset)
    units, X = load_features(dataset)
    names = detectors or default_detectors(dataset)
    fitted = fit_detectors(units, X, names, log)
    scores = score_all(fitted, X)
    weights = severity_weights(scores, units, fitted) if config.DATASETS[dataset].labelled else None
    voted = vote(scores, X, fitted, weights)
    z = fitted["D3"].z(X) if "D3" in fitted else pd.DataFrame({"z_error": 0.0, "z_lines": 0.0}, index=X.index)

    flagged = voted.index[voted["severity"].notna()]
    rows = []
    for i in flagged:
        u, r = units.loc[i], scores.loc[i]
        dets = [n for n in fitted if r[f"{n}_flag"]] + (["D3"] if r["error_spike"] and not r.get("D3_flag") else [])
        rows.append({"anomaly_id": ids.anomaly_id(dataset, u["unit_id"], u["start"], u["end"], dets),
                     "unit_id": u["unit_id"], "start": u["start"], "end": u["end"], "detectors": dets,
                     "score": round(float(voted.loc[i, "score"]), 4), "severity": voted.loc[i, "severity"],
                     "reason": _reason(r, X.loc[i], fitted, z.loc[i]), "evidence_ids": [], "_idx": i,
                     "_split": u["split"]})
    an = pd.DataFrame(rows)
    evidence, explanations = [], {}
    if len(an):
        sev_rank = an["severity"].map({"High": 0, "Medium": 1, "Low": 2})
        an = an.assign(_rank=sev_rank).sort_values(["_rank", "score", "start"], ascending=[True, False, True])
        # every anomaly: window stats vs the training baseline
        for k, a in an.iterrows():
            x, zz = X.loc[a["_idx"]], z.loc[a["_idx"]]
            ref = f"units.parquet unit_id={a['unit_id']}"
            evidence.append({"evidence_id": ids.evidence_id(dataset, "window_stats", ref), "kind": "window_stats", "ref": ref,
                             "summary": f"{int(x['n_lines'])} lines (z={zz['z_lines']:.1f}), {int(x['n_error'])} error lines "
                                        f"(z={zz['z_error']:.1f}), {int(x['new_templates'])} new event types; split={a['_split']}"})
            an.at[k, "evidence_ids"] = [evidence[-1]["evidence_id"]]
        top = an[an["_split"] != "train"].head(TOP_K_EVIDENCE)
        evidence += _deep_evidence(dataset, top, units, X, fitted, an, explanations)
    an_out = an[ANOMALIES_COLUMNS] if len(an) else pd.DataFrame(columns=ANOMALIES_COLUMNS)
    an_out.to_parquet(out / "anomalies.parquet", index=False)
    pd.DataFrame(evidence, columns=EVIDENCE_COLUMNS).drop_duplicates("evidence_id").to_parquet(out / "evidence.parquet", index=False)
    pd.concat([units[["unit_id", "split", "label"]], scores, voted], axis=1).to_parquet(out / "detector_scores.parquet", index=False)
    (out / "explanations.json").write_text(json.dumps(explanations, indent=2, default=str))
    with open(art / "detectors.pkl", "wb") as f:
        pickle.dump(fitted, f)
    thresholds = {n: {"threshold": d.threshold, "description": d.description,
                      **({"severity_weight": weights[n]} if weights else {})} for n, d in fitted.items()}
    (art / "thresholds.json").write_text(json.dumps(thresholds, indent=2))
    counts = an_out["severity"].value_counts().to_dict() if len(an_out) else {}
    log(f"[{dataset}] detectors {list(fitted)}: {len(an_out):,} anomalies {counts}")
    return {"detectors": list(fitted), "anomalies": int(len(an_out)), "by_severity": counts, "thresholds": thresholds}


def _deep_evidence(dataset, top, units, X, fitted, an, explanations) -> list[dict]:
    """Raw log lines, top event types, SHAP and a counterfactual for the top anomalies."""
    out_dir = config.processed_dir(dataset)
    tpl = pd.read_parquet(out_dir / "templates.parquet").set_index("template_id")
    texts = tpl["text"]
    names = tpl["name"] if "name" in tpl else pd.Series(dtype=object)
    counts = pd.read_parquet(out_dir / "counts.parquet")
    train_mask = units["split"].eq("train").to_numpy()
    train_share = counts.loc[train_mask].drop(columns="unit_id").sum() / max(units.loc[train_mask, "n_lines"].sum(), 1)
    con = duckdb.connect()
    ev_path = (out_dir / "events" / "*.parquet").as_posix()
    tpl_path = (out_dir / "templates.parquet").as_posix()
    picks, evidence = {}, []
    for k, a in top.iterrows():
        cond = unit_condition(dataset, a)
        lo, hi = con.execute(f"SELECT min(line_no), max(line_no) FROM read_parquet('{ev_path}') e WHERE {cond}").fetchone()
        sample = [r[0] for r in con.execute(
            f"""SELECT e.line_no FROM read_parquet('{ev_path}') e JOIN read_parquet('{tpl_path}') t USING (template_id)
                WHERE {cond} ORDER BY (e.level IN ('ERROR','FATAL') OR t.category = 'error') DESC,
                      (e.template_id >= 100000) DESC, e.line_no LIMIT 5""").fetchall()]
        picks[k] = (lo, hi, sample)
    raw = LineReader(config.DATASETS[dataset]).fetch({n for _, _, s in picks.values() for n in s})
    member = config.DATASETS[dataset].member
    for k, a in top.iterrows():
        i, ev_ids = a["_idx"], list(an.at[k, "evidence_ids"])
        lo, hi, sample = picks[k]
        ref = f"{member} lines {lo}-{hi}"
        lines_txt = " | ".join(f"{n}: {raw.get(n, '')[:160]}" for n in sample)
        evidence.append({"evidence_id": ids.evidence_id(dataset, "log_lines", ref), "kind": "log_lines", "ref": ref,
                         "summary": lines_txt})
        ev_ids.append(evidence[-1]["evidence_id"])
        row = counts.iloc[i].drop("unit_id")
        top_t = row[row > 0].sort_values(ascending=False).head(3)
        n_lines = float(units.loc[i, "n_lines"])
        desc = "; ".join(f"{c} x{int(v)} (expected {train_share.get(c, 0) * n_lines:.1f}) [{names.get(int(c[1:])) or ''}]: {str(texts.get(int(c[1:]), ''))[:90]}"
                         for c, v in top_t.items())
        ref_t = f"counts.parquet unit_id={a['unit_id']} top templates"
        evidence.append({"evidence_id": ids.evidence_id(dataset, "template", ref_t), "kind": "template", "ref": ref_t,
                         "summary": desc})
        ev_ids.append(evidence[-1]["evidence_id"])
        an.at[k, "evidence_ids"] = ev_ids
    # SHAP + counterfactual with the best model-based detector that flagged the unit
    for name in ("LGBM", "D5"):
        if name not in fitted:
            continue
        det = fitted[name]
        sel = [k for k, a in top.iterrows() if name in a["detectors"] and a["anomaly_id"] not in explanations]
        if not sel:
            continue
        idx = [top.at[k, "_idx"] for k in sel]
        shap_rows = _shap_top(det, X.loc[idx])
        med = X.loc[units["split"].eq("train").to_numpy(), det.cols].median()
        for k, i, sh in zip(sel, idx, shap_rows):
            a = top.loc[k]
            feat = sh[0]["feature"]
            cf = _counterfactual(det, X.loc[[i]], feat, float(med[feat]))
            explanations[a["anomaly_id"]] = {"detector": name, "shap": sh, "counterfactual": cf}
            ref_s = f"{name} SHAP unit_id={a['unit_id']}"
            nice = ", ".join(f"{s['feature']} {s['value']:+.3f}" for s in sh)
            evidence.append({"evidence_id": ids.evidence_id(dataset, "shap", ref_s), "kind": "shap", "ref": ref_s, "summary": nice})
            ref_c = f"{name} counterfactual unit_id={a['unit_id']}"
            evidence.append({"evidence_id": ids.evidence_id(dataset, "counterfactual", ref_c), "kind": "counterfactual",
                             "ref": ref_c, "summary": f"set {feat} from {cf['from_value']} to the training median "
                                                      f"{cf['to_value']} -> score {cf['new_score']} vs threshold "
                                                      f"{cf['threshold']}: {'back to normal' if cf['flips_to_normal'] else 'still flagged'}"})
            an.at[k, "evidence_ids"] = list(an.at[k, "evidence_ids"]) + [evidence[-2]["evidence_id"], evidence[-1]["evidence_id"]]
    return evidence
