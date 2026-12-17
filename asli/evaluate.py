"""Offline evaluation with per-case provenance and separate population metrics."""
import csv
from datetime import date
import io
from pathlib import Path
import re

from .engine import say
from .fetch import FetchError
from .local import fixture_index, folder_evidence, offline, read_json, read_text

LABELS = {"trap": "trap", "scam": "trap", "fraud": "trap", "fake": "trap", "1": "trap",
          "genuine": "genuine", "legitimate": "genuine", "legit": "genuine", "0": "genuine"}
KINDS = ("observed", "reported")
STATES = ("strong_flags", "no_strong_flags", "insufficient_evidence")


def normalize_url(value):
    scheme, delimiter, rest = value.strip().partition("://")
    replacements = {"hxxp": "http", "hxxps": "https"}
    scheme = replacements.get(scheme.casefold(), scheme)
    boundary = re.search(r"[/#?]", rest)
    i = boundary.start() if boundary else len(rest)
    return scheme + delimiter + rest[:i].replace("[.]", ".") + rest[i:] if delimiter else value


def scoped_path(root, value):
    if Path(value).is_absolute():
        raise ValueError("Fixture paths must be relative to the CSV directory.")
    path = (root / value).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Fixture path leaves the CSV directory.")
    return path


def safe_folder(root, directory, kind):
    names = ("report.json",) if kind == "reported" else ("product.html", "rdap.json", "prices.json")
    for name in names:
        if not (directory / name).resolve().is_relative_to(root):
            raise ValueError("Fixture file leaves the CSV directory.")
    return folder_evidence(directory, kind)


def evaluate(csv_path):
    root = Path(csv_path).resolve().parent
    reader = csv.DictReader(io.StringIO(read_text(csv_path), newline=""))
    header = [re.sub(r"[ -]+", "_", (field or "").strip().casefold()) for field in reader.fieldnames or []]
    if not {"url", "label"}.issubset(header) or len(header) != len(set(header)):
        raise ValueError("CSV needs unique field names including url and label.")
    reader.fieldnames = header
    fixtures = fixture_index()
    cases = []
    for i, row in enumerate(reader, 1):
        if None in row:
            raise ValueError(f"Row {i} has extra cells; quote values containing commas.")
        v = lambda name: (row.get(name) or "").strip()
        kind = v("evidence_type").casefold() or "observed"
        label = LABELS.get(v("label").casefold())
        result = {"case_id": say(v("case_id") or f"row-{i}", 50), "evidence_type": kind if kind in KINDS else "unknown",
                  "label": label, "verdict": "unscored", "flagged": [], "checked": [], "gaps": [], "predicted": None, "matched": None}
        cases.append(result)
        try:
            if not label or kind not in KINDS or not v("url"):
                raise ValueError("Missing URL or unsupported label/evidence type.")
            url = normalize_url(v("url"))  # internal only, never returned or fetched
            pointer = v("fixture_dir") or v("fixture")
            raw_date = v("date_checked") or v("as_of")
            if pointer:
                evidence = safe_folder(root, scoped_path(root, pointer), kind)
            elif kind == "observed" and v("product_html") and v("rdap_json"):
                evidence = {"html": read_text(scoped_path(root, v("product_html"))),
                            "rdap": read_json(scoped_path(root, v("rdap_json"))),
                            "quotes": read_json(scoped_path(root, v("price_json"))) if v("price_json") else None}
            elif (directory := fixtures.get(url)) and kind == "observed":
                evidence = folder_evidence(directory, kind)
                raw_date = raw_date or read_json(directory / "case.json")["as_of"]
            else:
                raise ValueError("No corresponding offline evidence files.")
            if kind == "reported" and not (v("source_url") or evidence.get("source_url")):
                raise ValueError("Reported evidence needs a source URL.")
            if not raw_date:
                raise ValueError("Missing as-of date; use date_checked (YYYY-MM-DD).")
            verdict = offline(url, date.fromisoformat(raw_date), evidence, kind)
            predicted = ({"strong_flags": "trap", "no_strong_flags": "genuine"}.get(verdict["verdict"])
                         if kind == "observed" else None)
            result.update(verdict=verdict["verdict"], flagged=verdict["flagged"], checked=verdict["checked"],
                          gaps=verdict["gaps"], predicted=predicted,
                          matched=(predicted == label) if predicted else None)
        except (OSError, ValueError, FetchError, RecursionError) as exc:
            result["note"] = say(exc, 140)
    return {"cases": cases, "populations": {kind: metrics([c for c in cases if c["evidence_type"] == kind], scores=(kind == "observed")) for kind in KINDS},
            "unsupported_rows": sum(c["evidence_type"] == "unknown" for c in cases)}


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def metrics(cases, *, scores):
    eligible = [c for c in cases if c["verdict"] != "unscored"]
    summary = {"states": {state: sum(c["verdict"] == state for c in eligible) for state in STATES},
               "rows": len(cases), "eligible": len(eligible), "unscored": len(cases) - len(eligible)}
    if not scores:
        return summary
    classified = [c for c in eligible if c["predicted"] is not None]
    genuine_results = [c for c in classified if c["label"] == "genuine"]
    false_alarms = sum(c["predicted"] == "trap" for c in genuine_results)
    return {**summary, "abstained": len(eligible) - len(classified), "classified": len(classified),
            "classification_coverage": ratio(len(classified), len(cases)),
            "false_alarms": false_alarms, "genuine_classified": len(genuine_results),
            "false_alarm_rate_on_classified_genuine": ratio(false_alarms, len(genuine_results))}


def lines(report):
    def pct(value):
        return "n/a" if value is None else f"{value:.1%}"

    for case in report["cases"]:
        flags = ",".join(case["flagged"]) or "none"
        verdict = case["verdict"]
        gaps = ",".join(case["gaps"]) if case["gaps"] else "none listed"
        outcome = ("report only, not scored" if case["evidence_type"] == "reported" else
                   "match" if case["matched"] else "mismatch" if case["matched"] is False else "not scored")
        detail = f" | {case['note']}" if case.get("note") else ""
        yield f"{case['case_id']} | {case['evidence_type']} | {verdict} | flags: {flags} | gaps: {gaps} | {outcome}{detail}"
    for kind, m in report["populations"].items():
        k = m["states"]
        yield (f"{kind}: {k['strong_flags']} strong flags, {k['no_strong_flags']} no strong flags on checks run, "
               f"{k['insufficient_evidence']} insufficient evidence, {m['unscored']} invalid/missing.")
        if kind == "observed":
            yield (f"  {m['classified']}/{m['rows']} classified (coverage {pct(m['classification_coverage'])}); "
                   f"{m['false_alarms']}/{m['genuine_classified']} false alarms on classified genuine rows "
                   f"({pct(m['false_alarm_rate_on_classified_genuine'])}).")
        else:
            yield "  Report-derived rows describe evidence availability only; no detection score."
    if report["unsupported_rows"]:
        yield f"Unsupported evidence type: {report['unsupported_rows']} row(s)."
