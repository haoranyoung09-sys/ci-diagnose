"""Structured report building and human-readable text formatting."""

from __future__ import annotations

import json
from pathlib import Path

from . import VERSION
from .classifier import classify
from .corpus import display_path
from .redaction import redact
from .windowing import LogSpan


def build_report(
    log_text: str,
    *,
    log_path: Path | None = None,
    fixture: dict[str, object] | None = None,
    truncated: bool = False,
    span: LogSpan | None = None,
) -> dict[str, object]:
    if span is None and truncated:
        span = LogSpan(log_text, True, None, None)
    result = classify(log_text, span=span)
    meta = fixture["meta"] if fixture else {}
    assert isinstance(meta, dict)
    expected = meta.get("label") if fixture else None
    return {
        "tool": "ci-doctor",
        "version": VERSION,
        "id": fixture["id"] if fixture else None,
        "log": display_path(log_path) if log_path else None,
        "category": result.category,
        "confidence": result.confidence,
        "confidence_level": result.confidence_level,
        "advisory": True,
        "signals": result.signals,
        "evidence": result.evidence,
        "next_steps": result.next_steps,
        "scores": result.scores,
        "alternates": result.alternates,
        "truncated": bool(result.truncated or truncated),
        "locations": result.locations or [],
        "prefix_stripped": result.prefix_stripped,
        "redacted": True,
        "expected_label": expected,
        "label_match": (result.category == expected) if expected else None,
        "notes": redact(str(meta["notes"])) if fixture else None,
        "source": meta.get("source") if fixture else None,
        "synthetic": meta.get("source") == "synthetic" if fixture else None,
        "host": meta.get("host") if fixture else None,
    }


def format_report(report: dict[str, object]) -> str:
    lines = [
        f"ci-doctor {VERSION}",
        f"id: {report['id'] or '-'}",
        f"log: {report['log'] or '-'}",
        f"category: {report['category']}",
        (
            f"confidence: {report['confidence']:.2f} "
            f"({report['confidence_level']})"
        ),
        "advisory: classification only; not a merge decision",
    ]
    if report.get("expected_label"):
        matched = "yes" if report["label_match"] else "NO"
        lines.append(f"expected_label: {report['expected_label']}")
        lines.append(f"label_match: {matched}")
    alternates = report.get("alternates") or []
    if alternates:
        lines.append("alternates: " + ", ".join(str(item) for item in alternates))
    signals = report.get("signals") or []
    if signals:
        lines.append("signals: " + "; ".join(str(item) for item in signals))
    if report.get("truncated"):
        lines.append(
            "truncated: middle omitted; L numbers are window lines, not original log lines"
        )
    if report.get("prefix_stripped"):
        lines.append("prefix_stripped: removed gh job/step/timestamp prefixes")
    lines.append("")
    lines.append("evidence:")
    evidence = report["evidence"]
    assert isinstance(evidence, list)
    if not evidence:
        lines.append("  (none)")
    else:
        for item in evidence:
            assert isinstance(item, dict)
            lines.append(f"  L{item['line']:<4} {item['text']}")
            source = item.get("source")
            if isinstance(source, dict):
                column = source.get("column")
                place = f"{source['path']}:{source['line']}"
                if isinstance(column, int):
                    place += f":{column}"
                log_line = item.get("log_line")
                note = f"source {place}"
                if isinstance(log_line, int) and log_line != item.get("line"):
                    note += f"; original log line {log_line}"
                lines.append(f"       {note}")
    lines.append("")
    lines.append("next_steps:")
    steps = report["next_steps"]
    assert isinstance(steps, list)
    for index, step in enumerate(steps, start=1):
        lines.append(f"  {index}. {step}")
    if report.get("notes"):
        lines.append("")
        lines.append("notes:")
        lines.append(f"  {report['notes']}")
    if report.get("expected_label") and report.get("label_match") is False:
        lines.append("")
        lines.append("scores: " + json.dumps(report["scores"], sort_keys=True))
    lines.append("")
    return "\n".join(lines)


def format_batch(payload: dict[str, object]) -> str:
    reports = payload["reports"]
    assert isinstance(reports, list)
    rows = [
        f"{'id':<32} {'category':<14} {'conf':<6} {'level':<6} {'expected':<14} match",
    ]
    blocks: list[str] = []
    for report in reports:
        assert isinstance(report, dict)
        if report["label_match"] is None:
            matched = "-"
        else:
            matched = "yes" if report["label_match"] else "NO"
        expected = report["expected_label"] or "-"
        rows.append(
            f"{str(report['id'] or '-'):<32} "
            f"{str(report['category']):<14} "
            f"{float(report['confidence']):<6.2f} "
            f"{str(report['confidence_level']):<6} "
            f"{str(expected):<14} {matched}"
        )
        blocks.append(format_report(report).rstrip())
    rows.append("")
    rows.append(
        f"{payload['matched']}/{payload['count']} fixtures matched the expected label."
    )
    failed = payload["failed"]
    assert isinstance(failed, list)
    if failed:
        rows.append("mismatches:")
        for item in failed:
            rows.append(f"  - {item}")
    rows.append("")
    return "\n".join(rows) + "\n\n" + "\n\n".join(blocks) + "\n"


def diagnose_fixture(fixture: dict[str, object]) -> dict[str, object]:
    log_path = fixture["log_path"]
    log_text = fixture["log_text"]
    assert isinstance(log_path, Path)
    assert isinstance(log_text, str)
    return build_report(log_text, log_path=log_path, fixture=fixture)
