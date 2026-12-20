"""Deterministic heuristic log classifier for taxonomy v0."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import CATEGORIES
from .locations import _collect_locations, _location_step
from .redaction import (
    _ANSI,
    _PRIVATE_KEY_BEGIN,
    _PRIVATE_KEY_END,
    _line_may_hold_secret,
    normalize_line,
    redact,
)
from .rules import COMPILED, NEEDLE_RULES, NEXT_STEPS, UNFILTERED
from .windowing import LogSpan, _split_lf_lines, prepare_span

MIN_SCORE = 6
MAX_EVIDENCE = 6
# Heaviest lines kept per category while scoring. The printed report still
# shows at most MAX_EVIDENCE. 32 is enough to preserve the top 6 for every
# fixture without storing a hit for every matching line of a huge log.
EVIDENCE_POOL = 32

# job \t step \t 2026-10-26T01:14:22.1038427Z message
_GH_JOB = re.compile(
    r"^([^\t\n]+)\t[^\t\n]+\t\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
)
_FAILED_STEP = re.compile(
    r"##\[error\]|process completed with exit code (?!0\b)\d+|\bexit code (?:[1-9]\d*)\b",
    re.IGNORECASE,
)


@dataclass
class Hit:
    line_no: int
    text: str
    category: str
    weight: int
    signal: str


@dataclass
class Classification:
    category: str
    confidence: float
    confidence_level: str
    evidence: list[dict[str, object]]
    next_steps: list[str]
    scores: dict[str, int]
    signals: list[str]
    alternates: list[str]
    truncated: bool
    prefix_stripped: bool
    locations: list[dict[str, object]] | None = None


def _job_name(raw: str) -> str | None:
    """GitHub job name from a `gh run view --log-failed` line, if present."""
    match = _GH_JOB.match(_ANSI.sub("", raw.rstrip("\n\r")))
    if match is None:
        return None
    return match.group(1)


def _failed_jobs(text: str) -> frozenset[str] | None:
    """Failed job names when the log mixes failed and successful jobs.

    Returns None when every line should be scored: no job prefixes, a single
    job, or every job failed.
    """
    if "\t" not in text:
        return None
    seen: dict[str, bool] = {}
    for raw in _split_lf_lines(text):
        name = _job_name(raw)
        if name is None:
            continue
        failed = _FAILED_STEP.search(normalize_line(raw)) is not None
        seen[name] = seen.get(name, False) or failed
    if len(seen) < 2:
        return None
    failed_names = frozenset(name for name, failed in seen.items() if failed)
    if not failed_names or len(failed_names) == len(seen):
        return None
    return failed_names


def confidence_level(confidence: float) -> str:
    if confidence >= 0.8:
        return "high"
    if confidence >= 0.6:
        return "medium"
    return "low"


def _as_float(value: float) -> float:
    return float(f"{value:.2f}")


def _consider_hit(pool: list[Hit], hit: Hit) -> None:
    """Keep the strongest EVIDENCE_POOL lines. The same line keeps the heavier hit."""
    for index, current in enumerate(pool):
        if current.line_no == hit.line_no:
            if hit.weight > current.weight:
                pool[index] = hit
            return
    if len(pool) < EVIDENCE_POOL:
        pool.append(hit)
        return
    worst_index = 0
    worst_key = (pool[0].weight, -pool[0].line_no)
    for index, current in enumerate(pool):
        key = (current.weight, -current.line_no)
        if key < worst_key:
            worst_key = key
            worst_index = index
    if (hit.weight, -hit.line_no) > worst_key:
        pool[worst_index] = hit


def _signals_in_rule_order(matched: list[bool], category: str | None) -> list[str]:
    """Signals follow COMPILED order, which is the order reports already show."""
    signals: list[str] = []
    for index, (rule, _pattern) in enumerate(COMPILED):
        if not matched[index]:
            continue
        if category is not None and rule.category != category:
            continue
        if rule.signal not in signals:
            signals.append(rule.signal)
    return signals


def _select_evidence(hits: list[Hit], category: str) -> list[Hit]:
    chosen = [hit for hit in hits if hit.category == category]
    if not chosen:
        chosen = list(hits)
    best: dict[int, Hit] = {}
    for hit in chosen:
        current = best.get(hit.line_no)
        if current is None or hit.weight > current.weight:
            best[hit.line_no] = hit
    ranked = sorted(best.values(), key=lambda hit: (-hit.weight, hit.line_no))
    top = ranked[:MAX_EVIDENCE]
    return sorted(top, key=lambda hit: hit.line_no)


def _tie_cache_eacces_with_lockfile(
    scores: dict[str, int], matched: list[bool]
) -> None:
    """Keep a bare cache EACCES under the threshold, or tie it with deps."""
    eacces = any(
        matched[index] and rule.signal == "cache path EACCES"
        for index, (rule, _pattern) in enumerate(COMPILED)
    )
    if eacces and scores["deps"] >= MIN_SCORE and scores["infra"] < scores["deps"]:
        scores["infra"] = scores["deps"]


def _drop_exit_137_when_host_is_named(
    scores: dict[str, int], matched: list[bool]
) -> None:
    """Exit 137 is the host signal only when the log names nothing stronger."""
    exit_index = None
    named = False
    for index, (rule, _pattern) in enumerate(COMPILED):
        if not matched[index] or rule.category != "infra":
            continue
        if rule.signal == "process exited with code 137":
            exit_index = index
        elif rule.weight >= MIN_SCORE:
            named = True
    if exit_index is None or not named:
        return
    matched[exit_index] = False
    scores["infra"] -= COMPILED[exit_index][0].weight


def classify(text: str, span: LogSpan | None = None) -> Classification:
    """Classify log text. Does not read fixture labels."""
    if span is None:
        span = prepare_span(text)
    body = span.text
    truncated = span.truncated
    failed_jobs = _failed_jobs(body)
    scores = {category: 0 for category in CATEGORIES}
    matched = [False] * len(COMPILED)
    pools: dict[str, list[Hit]] = {category: [] for category in CATEGORIES}
    prefix_stripped = False
    last_text = ""
    last_line = 0
    in_group = False
    ignore_continue = False
    in_private_key = False

    has_ansi = "\x1b[" in body
    has_cr = "\r" in body
    has_group_markers = "##[" in body
    # Whole-body C-level fastsearch narrows 216 rules down to the handful
    # whose required literals actually appear anywhere in the log window.
    scan_body = _ANSI.sub("", body) if has_ansi else body
    if has_cr:
        scan_body = scan_body.replace("\r", " ")
    lowered_body = scan_body.lower()
    has_priv_key = "private key-----" in lowered_body
    active_needle_map: dict[str, tuple[int, ...]] = {
        needle: indexes
        for needle, indexes in NEEDLE_RULES.items()
        if needle in lowered_body
    }
    active_needles = tuple(active_needle_map)
    active_unfiltered = tuple(
        index for index in UNFILTERED if COMPILED[index][1].search(scan_body) is not None
    )
    has_gh_prefix = "Z " in scan_body or "Z\t" in scan_body
    del lowered_body
    if scan_body is not body:
        del scan_body
    has_any_candidates = bool(active_needles or active_unfiltered)

    window_lines = _split_lf_lines(body)
    for line_no, raw in enumerate(window_lines, start=1):
        if failed_jobs is not None:
            job = _job_name(raw)
            if job is not None and job not in failed_jobs:
                continue
        if has_ansi or has_cr or has_gh_prefix:
            cleaned = normalize_line(raw)
            if cleaned != raw.rstrip("\n\r"):
                prefix_stripped = True
        else:
            cleaned = raw.rstrip()
            if cleaned != raw:
                prefix_stripped = True
        if not cleaned or cleaned.isspace():
            continue
        if has_priv_key:
            if in_private_key:
                if _PRIVATE_KEY_END.search(cleaned):
                    in_private_key = False
                last_line = line_no
                last_text = "[REDACTED_PRIVATE_KEY]"
                continue
            if _PRIVATE_KEY_BEGIN.search(cleaned):
                if not _PRIVATE_KEY_END.search(cleaned):
                    in_private_key = True
                last_line = line_no
                last_text = "[REDACTED_PRIVATE_KEY]"
                continue
        lowered_raw = cleaned.lower()
        # A continue-on-error step is noise inside its Actions group.
        if has_group_markers:
            if lowered_raw.startswith("##[group]"):
                in_group = True
                ignore_continue = False
                continue
            if "##[endgroup]" in lowered_raw:
                in_group = False
                ignore_continue = False
                continue
            if ignore_continue:
                continue
            if (
                in_group
                and ("##[warning]" in lowered_raw or "##[notice]" in lowered_raw)
                and "continue-on-error" in lowered_raw
            ):
                ignore_continue = True
                continue
        last_line = line_no
        if not has_any_candidates:
            last_text = cleaned
            continue
        line_candidates: set[int] = set(active_unfiltered)
        for needle, indexes in active_needle_map.items():
            if needle in lowered_raw:
                line_candidates.update(indexes)
        if not line_candidates:
            last_text = cleaned
            continue
        redacted_line = redact(cleaned) if _line_may_hold_secret(cleaned) else cleaned
        last_text = redacted_line
        for index in line_candidates:
            if matched[index]:
                continue
            rule, pattern = COMPILED[index]
            if pattern.search(redacted_line) is None:
                continue
            matched[index] = True
            scores[rule.category] += rule.weight
            _consider_hit(
                pools[rule.category],
                Hit(
                    line_no=line_no,
                    text=redacted_line,
                    category=rule.category,
                    weight=rule.weight,
                    signal=rule.signal,
                ),
            )

    _tie_cache_eacces_with_lockfile(scores, matched)
    _drop_exit_137_when_host_is_named(scores, matched)
    hits = [hit for pool in pools.values() for hit in pool]
    known_ranked = sorted(
        ((cat, score) for cat, score in scores.items() if cat != "unknown"),
        key=lambda item: (-item[1], item[0]),
    )
    top_category, top_score = known_ranked[0]
    second_score = known_ranked[1][1]
    leaders = [cat for cat, score in known_ranked if score == top_score and score >= MIN_SCORE]
    close = [
        cat
        for cat, score in known_ranked
        if cat != top_category and score >= MIN_SCORE and top_score - score <= 2
    ]

    if len(leaders) > 1:
        category = "unknown"
        confidence = 0.42
        alternates = leaders
        evidence_hits = _select_evidence(hits, "unknown") or _select_evidence(
            hits, leaders[0]
        )
        signals = [hit.signal for hit in evidence_hits]
        signals.append("tie between " + ", ".join(leaders))
    elif top_score < MIN_SCORE:
        category = "unknown"
        best_any = max(top_score, scores["unknown"])
        confidence = _as_float(0.2 + 0.03 * min(best_any, 5))
        alternates = []
        evidence_hits = _select_evidence(hits, "unknown")
        if not evidence_hits and last_text:
            safe_last = redact(last_text) if _line_may_hold_secret(last_text) else last_text
            evidence_hits = [
                Hit(last_line, safe_last, "unknown", 0, "last log line")
            ]
        signals = _signals_in_rule_order(matched, None)
        if signals:
            signals.append("below the v0 decision threshold")
        else:
            signals.append("no taxonomy signal")
    else:
        category = top_category
        margin_ratio = (top_score - second_score) / top_score
        strength = min(top_score / 24.0, 1.0)
        confidence = 0.62 + 0.2 * strength + 0.12 * margin_ratio
        alternates = close
        if close:
            confidence = min(confidence, 0.64)
        confidence = _as_float(max(0.6, min(0.93, confidence)))
        evidence_hits = _select_evidence(hits, category)
        signals = _signals_in_rule_order(matched, category)

    deduped: list[str] = []
    for signal in signals:
        if signal not in deduped:
            deduped.append(signal)

    locations = _collect_locations(
        window_lines, [hit.line_no for hit in evidence_hits], span
    )
    evidence: list[dict[str, object]] = []
    for hit in evidence_hits:
        item: dict[str, object] = {
            "line": hit.line_no,
            "text": hit.text[:300],
            "log_line": span.log_line(hit.line_no, hit.text),
        }
        for loc in locations:
            if loc.get("window_line") == hit.line_no:
                item["source"] = {
                    "path": loc["path"],
                    "line": loc["line"],
                    "column": loc["column"],
                }
                break
        evidence.append(item)
    steps = list(NEXT_STEPS[category])
    if locations:
        steps.insert(0, _location_step(locations, category))

    return Classification(
        category=category,
        confidence=confidence,
        confidence_level=confidence_level(confidence),
        evidence=evidence,
        next_steps=steps,
        scores=scores,
        signals=deduped,
        alternates=alternates,
        truncated=truncated,
        prefix_stripped=prefix_stripped,
        locations=locations,
    )
