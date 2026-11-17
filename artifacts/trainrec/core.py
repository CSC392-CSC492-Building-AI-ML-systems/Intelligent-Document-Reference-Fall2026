"""Training records: one format for SFT and preference data (KAN-103, KAN-81, KAN-82).

Design: docs/KAN-16-training-records.md.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable, Sequence

from contracts import evidence_id
from contracts.events import MISTAKES, RESULTS, SECRET_SIGNS, apply_corrections, normalize_tool, validate_session

RECORD_SCHEMA = "trainrec-v1"
TASK = "annotate"
# The answer Model 1 gives for one event: Group 2's AnnotationStandard v1.0 body.
# Training answers and the serving parser (understanding.streaming) use exactly
# these fields, always all of them, so the model is trained on what it is asked for.
ANN_FIELDS = ("goal", "tool", "subtools", "result", "mistake", "mistake_note", "secrets", "summary", "depth")
# The fields a preference pair may teach (docs/KAN-12-flywheel.md section 2.1 R4): the scored tags plus goal and
# summary. A correction to any other field still reaches the SFT answer and the provenance, but makes no pair.
TRAINED_FIELDS = ("goal", "tool", "result", "mistake", "summary")
CONTEXT_EVENTS = 8


def response_labels(obj: dict | None, fallback_goal: str = "Run a command") -> dict:
    """Canonical AnnotationStandard answer: every field present and valid.

    Used for training answers (from stored annotations) and for parsing model
    replies, so both sides of training/serving have one shape. Bad values fall
    back to a safe default instead of raising.
    """
    obj = obj if isinstance(obj, dict) else {}

    def text(k: str, limit: int) -> str | None:
        v = obj.get(k)
        return v.strip()[:limit] if isinstance(v, str) and v.strip() else None

    def names(k: str, allowed: frozenset | None = None) -> list:
        v = obj.get(k)
        out: list = []
        for x in v if isinstance(v, list) else []:
            if isinstance(x, str):
                x = x if allowed is not None else normalize_tool(x)
                if (allowed is None or x in allowed) and x != "none" and x not in out:
                    out.append(x)
        return out

    goal = text("goal", 200) or fallback_goal
    mistake = obj.get("mistake")
    if mistake is True:
        mistake = "other"
    depth = obj.get("depth")
    return {
        "goal": goal,
        "tool": normalize_tool(obj.get("tool")) if isinstance(obj.get("tool"), str) else "none",
        "subtools": names("subtools"),
        "result": obj["result"] if isinstance(obj.get("result"), str) and obj["result"] in RESULTS else "unknown",
        "mistake": mistake if isinstance(mistake, str) and mistake in MISTAKES else "none",
        "mistake_note": text("mistake_note", 300) or "",
        "secrets": names("secrets", SECRET_SIGNS),
        "summary": text("summary", 1000) or goal,
        "depth": depth if isinstance(depth, int) and not isinstance(depth, bool) and depth >= -1 else 0,
    }
OUTPUT_CHARS = 1000
DIFF_CHARS = 2000

# Policy: which sessions may become training data. Override per run.
ALLOWED_CONSENT = frozenset({"recorded-by-owner", "consented", "synthetic"})
BLOCKED_LICENSES = frozenset({"", "none", "all-rights-reserved", "proprietary", "unknown"})


class NotScrubbed(ValueError):
    pass


def allowed(header: dict, consent: Iterable[str] = ALLOWED_CONSENT, blocked: Iterable[str] = BLOCKED_LICENSES) -> tuple[bool, str]:
    if "version" not in (header.get("redaction") or {}):
        return False, "not scrubbed"
    prov = header.get("provenance") or {}
    if prov.get("consent") not in set(consent):
        return False, f"consent {prov.get('consent')!r} not allowed"
    lic = (prov.get("license") or "").strip().lower()
    if lic in {b.lower() for b in blocked}:
        return False, f"license {prov.get('license')!r} not allowed"
    return True, "ok"


def _clip(s: str | None, n: int) -> str | None:
    if s is None or len(s) <= n:
        return s
    return s[: n // 4] + f"\n[... {len(s) - n} characters trimmed ...]\n" + s[-(n - n // 4) :]


def compact(ev: dict) -> dict:
    """What a model sees of one event."""
    if ev["type"] == "command":
        return {"id": ev["id"], "type": "command", "command": ev["command"], "cwd": ev.get("cwd"),
                "exit_code": ev.get("exit_code"), "output": _clip(ev.get("output"), OUTPUT_CHARS)}
    if ev["type"] == "file_edit":
        return {"id": ev["id"], "type": "file_edit", "path": ev["path"], "tool": ev["tool"], "change": ev["change"],
                "is_config": ev["is_config"], "diff": _clip(ev.get("diff"), DIFF_CHARS)}
    raise ValueError(ev["type"])


def _labels(ann: dict) -> dict:
    return response_labels(ann)


def _record_id(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def closed_at(ev: dict, command_close: dict[str, float] | None = None) -> float:
    """When an event was complete, i.e. when a live annotator could first see all of it:
    a command at its end (output included), a file edit at its own end (``t_end``,
    later than ``t`` for a suspended editor), never before the command that made it."""
    if ev["type"] == "command":
        end = ev.get("t_end")
        return float(end) if isinstance(end, (int, float)) and not isinstance(end, bool) else float(ev["t"])
    t = float(ev["t"])
    end = ev.get("t_end")
    if isinstance(end, (int, float)) and not isinstance(end, bool):
        t = max(t, float(end))  # an edit in a suspended editor is only finished when it is saved
    return max(t, (command_close or {}).get(ev.get("command_id"), t))


def time_order(events: Iterable[dict]) -> list[dict]:
    """Commands and file edits in the order they were **completed**.

    That is the order the live annotator receives them, so a step's
    "earlier events" are exactly what existed when it closed: a long command
    that started first but finished later (a server, a build in the
    background) is not context for the short ones that ran meanwhile, so its
    later output can't leak into their records. Ties: a file edit after the
    command that made it, then by start time and id, never by file order."""
    steps = [e for e in events if e.get("type") in ("command", "file_edit")]
    cmd_close = {e["id"]: closed_at(e) for e in steps if e["type"] == "command"}
    return sorted(steps, key=lambda e: (closed_at(e, cmd_close), 0 if e["type"] == "command" else 1, e["t"], e["id"]))


def label_scrubber(header: dict, events: Sequence[dict]):
    """One scrubber per export, numbering after every placeholder already in the session."""
    from capture.scrubbing import PlaceholderMap, Scrubber

    return Scrubber(mapping=PlaceholderMap.after(header, list(events)))


def scrub_labels(header: dict, anns: list[dict], events: Sequence[dict] = (), scrubber=None) -> list[dict]:
    """Re-scrub every label string before it becomes training data.

    Labels come from a model or from people (corrections, review notes): a
    person can paste a token into a correction. Free text is scrubbed; a
    label whose ``tool``/``subtools`` contain a secret (a tool name can't hold
    a placeholder) is left out. Numbering continues after every placeholder
    already in the session (header counts **and** the events, which can be
    newer than the header), so no placeholder changes meaning. Pass the same
    ``scrubber`` for chosen and rejected labels so a value gets one number."""
    scrubber = scrubber or label_scrubber(header, list(events) or anns)
    keys = ("goal", "summary", "mistake_note")
    out = []
    for a in anns:
        names = ([a["tool"]] if isinstance(a.get("tool"), str) else []) + \
            [s for s in a.get("subtools") or [] if isinstance(s, str)]
        if names and scrubber.scrub_texts(names) != names:
            continue
        fields = [k for k in keys if isinstance(a.get(k), str) and a[k]]
        if fields:
            clean = scrubber.scrub_texts([a[k] for k in fields])
            a = {**a, **dict(zip(fields, clean))}
        out.append(a)
    return out


def _prepare(header: dict, events: Sequence[dict], scrubber=None):
    if "version" not in (header.get("redaction") or {}):
        raise NotScrubbed(f"session {header.get('id')!r} has no redaction block; refusing to export")
    errs = validate_session(header, events)
    if errs:
        raise ValueError(f"session {header.get('id')!r} is not valid events-v1: {errs[:3]}")
    corrected = apply_corrections(events)
    steps = time_order(corrected)
    order = {e["id"]: i for i, e in enumerate(steps)}
    anns = scrub_labels(header, [e for e in corrected if e.get("type") == "annotation" and e.get("target") in order],
                        events, scrubber)
    anns.sort(key=lambda a: order[a["target"]])
    ann_by_target = {a["target"]: a for a in anns}
    by_id = {e["id"]: e for e in steps}
    return corrected, steps, order, anns, ann_by_target, by_id


def _input(header: dict, steps, order, ann_by_target, target: dict, n_context: int) -> dict:
    i = order[target["id"]]
    past = steps[max(0, i - n_context) : i]  # strictly before the target: no future leakage
    context = []
    for e in past:
        c = compact(e)
        a = ann_by_target.get(e["id"])
        if a is not None:
            c["label"] = _labels(a)  # earlier (corrected) labels: goal context
        context.append(c)
    return {"session_term": header.get("term"), "context": context, "target": compact(target)}


def _provenance(header: dict, ann: dict, evidence: list[str], authors: list[str]) -> dict:
    prov = header.get("provenance") or {}
    return {"session": header["id"], "evidence": evidence, "annotation": ann["id"],
            "redaction": header["redaction"]["version"], "consent": prov.get("consent"),
            "license": prov.get("license"), "source": prov.get("source"),
            "label_source": ("human-corrected" if ann.get("changed_fields")
                             else "human-reviewed" if ann.get("reviewed") else (ann.get("model") or "unknown")),
            "correction_authors": authors}


def export_sft(header: dict, events: Sequence[dict], n_context: int = CONTEXT_EVENTS) -> list[dict]:
    _, steps, order, anns, ann_by_target, by_id = _prepare(header, events)
    authors = _authors(events)
    out = []
    for a in anns:
        target = by_id[a["target"]]
        inp = _input(header, steps, order, ann_by_target, target, n_context)
        ev_ids = [evidence_id(header["id"], c["id"]) for c in inp["context"]] + [evidence_id(header["id"], target["id"])]
        out.append({
            "schema": RECORD_SCHEMA, "kind": "sft", "task": TASK,
            "id": _record_id("sft", header["id"], a["id"], _labels(a)),
            "input": inp, "output": _labels(a),
            "provenance": _provenance(header, a, ev_ids, authors.get(a["id"], [])),
        })
    return out


def _authors(events: Sequence[dict]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for e in events:
        if e.get("type") == "correction":
            out.setdefault(e["target"], [])
            if e.get("author") not in out[e["target"]]:
                out[e["target"]].append(e.get("author"))
    return out


def export_preferences(header: dict, events: Sequence[dict], n_context: int = CONTEXT_EVENTS) -> list[dict]:
    """chosen = the human-corrected labels, rejected = what the model said. Only where a correction changed a
    field in ``TRAINED_FIELDS``; the other fields of ``rejected`` are set to the corrected values (R4)."""
    sc = label_scrubber(header, events)  # shared: a value gets the same placeholder in chosen and rejected
    _, steps, order, anns, ann_by_target, by_id = _prepare(header, events, sc)
    originals = {e["id"]: e for e in scrub_labels(header, [e for e in events if e.get("type") == "annotation"], events, sc)}
    authors = _authors(events)
    out = []
    for a in anns:
        if not a.get("corrected_fields") or a["id"] not in originals:
            continue
        chosen, rejected = _labels(a), _labels(originals[a["id"]])
        if all(chosen[f] == rejected[f] for f in TRAINED_FIELDS):
            continue  # no trained field changed (same value, or only depth/subtools/...): no preference signal (R4)
        # the pair differs in trained fields only, so DPO never learns from a bookkeeping correction (R4)
        rejected = {**chosen, **{f: rejected[f] for f in TRAINED_FIELDS}}
        target = by_id[a["target"]]
        inp = _input(header, steps, order, ann_by_target, target, n_context)
        ev_ids = [evidence_id(header["id"], c["id"]) for c in inp["context"]] + [evidence_id(header["id"], target["id"])]
        out.append({
            "schema": RECORD_SCHEMA, "kind": "preference", "task": TASK,
            "id": _record_id("pref", header["id"], a["id"], chosen, rejected),
            "input": inp, "chosen": chosen, "rejected": rejected,
            "provenance": _provenance(header, a, ev_ids, authors.get(a["id"], [])),
        })
    return out


def validate_record(r: Any) -> list[str]:
    errs = []
    if not isinstance(r, dict):
        return ["record: not an object"]
    for k in ("schema", "kind", "task", "id", "input", "provenance"):
        if k not in r:
            errs.append(f"missing {k!r}")
    if errs:
        return errs
    if r["schema"] != RECORD_SCHEMA:
        errs.append(f"schema {r['schema']!r}")
    if r["kind"] == "sft":
        if not isinstance(r.get("output"), dict):
            errs.append("sft record needs output")
    elif r["kind"] == "preference":
        if not isinstance(r.get("chosen"), dict) or not isinstance(r.get("rejected"), dict):
            errs.append("preference record needs chosen and rejected")
        elif r["chosen"] == r["rejected"]:
            errs.append("chosen == rejected")
    else:
        errs.append(f"kind {r['kind']!r}")
    inp = r["input"]
    if not isinstance(inp, dict) or "target" not in inp or not isinstance(inp.get("context"), list):
        errs.append("input needs target and context")
    p = r["provenance"]
    for k in ("session", "evidence", "redaction", "consent", "license"):
        if k not in p:
            errs.append(f"provenance missing {k!r}")
    return errs
