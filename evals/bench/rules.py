"""Benchmark pass rules: load, freeze, verify, evaluate (KAN-64).

The job of this module is governance, not scoring. It answers four questions:

1. **What is a rule?** A named metric, a split, a baseline (the no-model floor, a
   reference run, or an absolute target) and a *margin parameter* referenced by
   name. No threshold is written inside a rule, so two tickets that must use the
   same number (KAN-64's dev gate and KAN-40's held-out margin) read the same
   parameter by construction.
2. **What happens when a number has not been agreed?** :func:`load_rules` raises
   :class:`UnsetThresholdError` and names every unset slot, the ticket that must
   supply it and its owner. There is no default. A benchmark that quietly
   defaults a threshold is worse than one that refuses to run.
3. **How is a rules file frozen?** :func:`content_hash` hashes the canonical JSON
   of the file with ``freeze.content_hash`` removed, so the margins, the sign-off
   list, the freeze date and the freeze commit are all covered.
   :func:`verify_freeze` recomputes it and checks ``freeze.at_commit`` is an
   ancestor of HEAD.
4. **How does a later run prove it used the frozen rules?** Every report embeds
   :func:`provenance` (version + content hash + freeze commit).
   :func:`check_provenance` compares a recorded provenance block against a live
   rules file, so an edit after the freeze fails instead of passing silently.

The split guard lives here too: the ``test`` split cannot be evaluated unless the
run is tagged as the final audit *and* the rules file is frozen.
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

log = logging.getLogger(__name__)

SCHEMA_ID = "autodocs-bench-rules/1"
UNSET_KEY = "__unset__"
DIRECTIONS = ("higher_is_better", "lower_is_better")
BASELINES = ("floor", "reference", "absolute")
SPLITS = ("dev", "test")

#: Statuses a single check can have. ``n/a`` is deliberately not a pass: a metric
#: a candidate did not produce must be visible, never silently skipped.
PASS, FAIL, NA, EXEMPT = "pass", "fail", "n/a", "exempt"


class RulesError(Exception):
    """Base class for every rules-file problem."""


class RulesSchemaError(RulesError):
    """The rules file does not match ``autodocs-bench-rules/1``."""


class UnsetThresholdError(RulesError):
    """A threshold slot has not been agreed yet, so nothing can be gated on it."""


class MissingFloorError(RulesError):
    """A floor-relative (or reference-relative) rule has no baseline value."""


class FreezeViolationError(RulesError):
    """The freeze block is inconsistent with the file's contents."""


class SplitGuardError(RulesError):
    """Someone tried to score the held-out split outside the final audit."""


# --------------------------------------------------------------------------- #
# unset slots
# --------------------------------------------------------------------------- #


def is_unset(value: Any) -> bool:
    """True for an unset-parameter marker ``{"__unset__": true, ...}``."""
    return isinstance(value, Mapping) and value.get(UNSET_KEY) is True


def find_unset(doc: Any, path: str = "") -> list[tuple[str, Mapping]]:
    """Every unset slot in the document, as ``(json path, slot)`` pairs."""
    found: list[tuple[str, Mapping]] = []
    if is_unset(doc):
        return [(path or "$", doc)]
    if isinstance(doc, Mapping):
        for key, value in doc.items():
            found += find_unset(value, f"{path}.{key}" if path else key)
    elif isinstance(doc, (list, tuple)):
        for i, value in enumerate(doc):
            found += find_unset(value, f"{path}[{i}]")
    return found


def describe_unset(slots: Sequence[tuple[str, Mapping]]) -> str:
    """A human-readable list of unset slots, with the ticket that must supply each."""
    lines = []
    for where, slot in slots:
        lines.append(
            f"  - {slot.get('name', where)} (at {where})\n"
            f"      units        : {slot.get('units', '?')}\n"
            f"      supplied by  : {slot.get('supplied_by', 'UNKNOWN TICKET')}\n"
            f"      owner        : {slot.get('owner', 'UNKNOWN OWNER')}\n"
            f"      what it is   : {slot.get('description', '(undocumented)')}"
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# canonical form and hashing
# --------------------------------------------------------------------------- #


def canonical_json(doc: Mapping) -> str:
    """Stable serialisation used for hashing: sorted keys, no insignificant space."""
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def content_hash(doc: Mapping) -> str:
    """sha256 of the canonical JSON with ``freeze.content_hash`` removed.

    Everything else is covered, including the margins, the freeze commit, the
    freeze date and the sign-off list, so none of them can be changed after the
    freeze without the hash moving.
    """
    stripped = json.loads(json.dumps(doc))
    freeze = stripped.get("freeze")
    if isinstance(freeze, dict):
        freeze.pop("content_hash", None)
    return hashlib.sha256(canonical_json(stripped).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# the rule set
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Rule:
    id: str
    metric: str
    split: str
    gating: bool
    baseline: str
    rationale: str
    margin_ref: str | None = None
    min_value_ref: str | None = None
    reference_id: str | None = None
    exempt_candidates: tuple[str, ...] = ()
    final_audit_only: bool = False


_RULE_KEYS = {
    "id",
    "metric",
    "split",
    "gating",
    "baseline",
    "rationale",
    "margin_ref",
    "min_value_ref",
    "reference_id",
    "exempt_candidates",
    "final_audit_only",
}


@dataclass
class Check:
    """The outcome of one rule against one candidate."""

    rule_id: str
    metric: str
    split: str
    gating: bool
    status: str
    value: float | None = None
    threshold: float | None = None
    op: str | None = None
    baseline_value: float | None = None
    margin: float | None = None
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "metric": self.metric,
            "split": self.split,
            "gating": self.gating,
            "status": self.status,
            "value": self.value,
            "threshold": self.threshold,
            "op": self.op,
            "baseline_value": self.baseline_value,
            "margin": self.margin,
            "detail": self.detail,
        }


@dataclass
class RuleSet:
    doc: dict
    path: Path | None = None
    rules: list[Rule] = field(default_factory=list)

    # -- plain accessors ---------------------------------------------------- #

    @property
    def version(self) -> str:
        return self.doc["version"]

    @property
    def freeze(self) -> dict:
        return self.doc["freeze"]

    @property
    def frozen(self) -> bool:
        return bool(self.freeze.get("frozen"))

    @property
    def metrics(self) -> dict:
        return {k: v for k, v in self.doc["metrics"].items() if not k.startswith("_")}

    @property
    def parameters(self) -> dict:
        return {k: v for k, v in self.doc["parameters"].items() if not k.startswith("_")}

    @property
    def selection(self) -> dict:
        return self.doc.get("selection", {})

    @property
    def floor_candidates(self) -> list[dict]:
        """The no-model floor runs, one per model, each naming the metrics it floors."""
        return list(self.doc.get("floor", {}).get("candidates", []))

    @property
    def floor_candidate_ids(self) -> list[str]:
        return [c["candidate_id"] for c in self.floor_candidates]

    def floor_candidate_for(self, metric: str) -> str | None:
        for c in self.floor_candidates:
            if metric in c.get("provides", ()):
                return c["candidate_id"]
        return None

    def direction(self, metric: str) -> str:
        return self.metrics[metric]["direction"]

    # -- parameters --------------------------------------------------------- #

    def parameter(self, name: str) -> float:
        """The agreed value of a named parameter, or a loud failure."""
        try:
            slot = self.parameters[name]
        except KeyError:
            raise RulesSchemaError(f"no such parameter: {name!r}") from None
        if is_unset(slot):
            raise UnsetThresholdError(
                f"parameter {name!r} has not been agreed yet, so no rule can be gated on it.\n"
                f"{describe_unset([(f'parameters.{name}', slot)])}\n"
                "  Fix: agree the number, record it here with agreed_on + agreed_by, then freeze.\n"
                "  Do NOT pass a default: the whole point of KAN-64 is that this number is\n"
                "  written down before anyone has seen a candidate's score."
            )
        return float(slot["value"])

    def unset_slots(self) -> list[tuple[str, Mapping]]:
        return find_unset(self.doc)

    def open_decisions(self) -> list[dict]:
        return [d for d in self.doc.get("decisions_required", []) if d.get("status") != "resolved"]

    def freeze_readiness(self) -> list[str]:
        """Everything that still stands between this file and a freeze."""
        reasons = [
            f"unset slot {slot.get('name', where)} (needs {slot.get('supplied_by', '?')})"
            for where, slot in self.unset_slots()
        ]
        reasons += [
            f"open decision {d['id']} (owner {d.get('owner', '?')})"
            for d in self.open_decisions()
            if d.get("status") == "open"
        ]
        return reasons

    # -- thresholds --------------------------------------------------------- #

    def rules_for(self, split: str, *, gating_only: bool = False) -> list[Rule]:
        return [r for r in self.rules if r.split == split and (r.gating or not gating_only)]

    def resolve_threshold(
        self,
        rule: Rule,
        *,
        baseline_values: Mapping[str, Mapping[str, float]] | None = None,
    ) -> tuple[str, float, float | None, float | None]:
        """Return ``(op, threshold, baseline_value, margin)`` for one rule.

        ``baseline_values`` maps a baseline id (``"floor"`` or a reference run id)
        to that run's flat metric mapping. Floor-relative thresholds are computed,
        never written down, which is the reference benchmark's conclusion: an
        absolute threshold set on fixtures means nothing.
        """
        direction = self.direction(rule.metric)
        op = ">=" if direction == "higher_is_better" else "<="

        if rule.baseline == "absolute":
            return op, self.parameter(rule.min_value_ref), None, None

        margin = self.parameter(rule.margin_ref)
        key = "floor" if rule.baseline == "floor" else rule.reference_id
        values = (baseline_values or {}).get(key)
        if values is None or rule.metric not in values or values[rule.metric] is None:
            raise MissingFloorError(
                f"rule {rule.id!r} is relative to {key!r} but no {key!r} value for "
                f"{rule.metric!r} was supplied.\n"
                f"  The floor must be a recorded run on real data (see rules.json floor.source, "
                f"supplied by KAN-61).\n"
                "  Refusing to guess a baseline."
            )
        base = float(values[rule.metric])
        if rule.baseline == "floor":
            # Beat the no-model floor by `margin`.
            threshold = base + margin if direction == "higher_is_better" else base - margin
        else:
            # Stay within `margin` of a reference run (KAN-44: streaming vs batch).
            threshold = base - margin if direction == "higher_is_better" else base + margin
        return op, threshold, base, margin


# --------------------------------------------------------------------------- #
# loading and validation
# --------------------------------------------------------------------------- #


def _require(doc: Mapping, key: str, kind: type | tuple[type, ...], where: str) -> Any:
    if key not in doc:
        raise RulesSchemaError(f"{where}: missing {key!r}")
    if not isinstance(doc[key], kind):
        raise RulesSchemaError(f"{where}.{key}: expected {kind}, got {type(doc[key]).__name__}")
    return doc[key]


def _validate_parameters(params: Mapping) -> None:
    for name, slot in params.items():
        if name.startswith("_"):
            continue
        if not isinstance(slot, Mapping):
            raise RulesSchemaError(f"parameters.{name}: expected an object")
        if is_unset(slot):
            for required in ("name", "units", "supplied_by", "owner", "description"):
                if not slot.get(required):
                    raise RulesSchemaError(
                        f"parameters.{name}: an unset slot must document {required!r} so a reader "
                        "knows who owes the number"
                    )
            continue
        if "value" not in slot:
            raise RulesSchemaError(
                f"parameters.{name}: must be either unset ({UNSET_KEY}: true) or carry a value"
            )
        if not isinstance(slot["value"], (int, float)) or isinstance(slot["value"], bool):
            raise RulesSchemaError(f"parameters.{name}.value: expected a number")
        # A number may not appear without a recorded agreement. This is the
        # mechanical half of "pass rules are written down before results are seen".
        if not slot.get("agreed_on") or not slot.get("agreed_by"):
            raise RulesSchemaError(
                f"parameters.{name}: a value needs 'agreed_on' (date) and 'agreed_by' (who). "
                "A threshold without a sign-off trail is indistinguishable from one tuned to a "
                "number someone had already seen."
            )


def _validate_metrics(metrics: Mapping) -> None:
    for name, spec in metrics.items():
        if name.startswith("_"):
            continue
        if not isinstance(spec, Mapping):
            raise RulesSchemaError(f"metrics.{name}: expected an object")
        if spec.get("direction") not in DIRECTIONS:
            raise RulesSchemaError(f"metrics.{name}.direction: expected one of {DIRECTIONS}")
        if not spec.get("source"):
            raise RulesSchemaError(
                f"metrics.{name}.source: name the code that defines this metric, so the rule and "
                "the scorer cannot drift apart"
            )


def _validate_floor(rs: RuleSet) -> None:
    """Every floor-relative rule must be covered by exactly one floor candidate."""
    floor = rs.doc.get("floor")
    if not isinstance(floor, Mapping) or not isinstance(floor.get("candidates"), list):
        raise RulesSchemaError("floor.candidates: expected a list of floor runs")
    seen: dict[str, str] = {}
    for c in floor["candidates"]:
        if not c.get("candidate_id") or not c.get("description"):
            raise RulesSchemaError("floor.candidates[]: needs candidate_id and description")
        for metric in c.get("provides", ()):
            if metric not in rs.metrics:
                raise RulesSchemaError(
                    f"floor candidate {c['candidate_id']!r} provides unknown metric {metric!r}"
                )
            if metric in seen:
                raise RulesSchemaError(
                    f"metric {metric!r} is floored by both {seen[metric]!r} and "
                    f"{c['candidate_id']!r}; a metric has exactly one floor"
                )
            seen[metric] = c["candidate_id"]
    for rule in rs.rules:
        if rule.baseline == "floor" and rule.metric not in seen:
            raise RulesSchemaError(
                f"rule {rule.id!r} is floor-relative but no floor candidate provides "
                f"{rule.metric!r}. Pass rules here are relative to a measured no-model floor; "
                "a rule without one has nothing to be relative to."
            )


def _parse_rule(raw: Mapping, known_metrics: Iterable[str], known_params: Iterable[str]) -> Rule:
    unknown = set(raw) - _RULE_KEYS
    if unknown:
        raise RulesSchemaError(f"rule {raw.get('id')!r}: unknown keys {sorted(unknown)}")
    for key in ("id", "metric", "split", "baseline", "rationale"):
        _require(raw, key, str, f"rule {raw.get('id')!r}")
    _require(raw, "gating", bool, f"rule {raw['id']!r}")
    if raw["metric"] not in set(known_metrics):
        raise RulesSchemaError(
            f"rule {raw['id']!r}: metric {raw['metric']!r} is not in the metrics catalog. "
            "An unknown metric is an error, not a rule that is silently skipped."
        )
    if raw["split"] not in SPLITS:
        raise RulesSchemaError(f"rule {raw['id']!r}: split must be one of {SPLITS}")
    if raw["baseline"] not in BASELINES:
        raise RulesSchemaError(f"rule {raw['id']!r}: baseline must be one of {BASELINES}")

    params = set(known_params)
    if raw["baseline"] == "absolute":
        ref = raw.get("min_value_ref")
        if not ref:
            raise RulesSchemaError(f"rule {raw['id']!r}: absolute rules need min_value_ref")
        if ref not in params:
            raise RulesSchemaError(f"rule {raw['id']!r}: min_value_ref {ref!r} is not a parameter")
    else:
        ref = raw.get("margin_ref")
        if not ref:
            raise RulesSchemaError(f"rule {raw['id']!r}: {raw['baseline']} rules need margin_ref")
        if ref not in params:
            raise RulesSchemaError(f"rule {raw['id']!r}: margin_ref {ref!r} is not a parameter")
        if raw["baseline"] == "reference" and not raw.get("reference_id"):
            raise RulesSchemaError(f"rule {raw['id']!r}: reference rules need reference_id")

    return Rule(
        id=raw["id"],
        metric=raw["metric"],
        split=raw["split"],
        gating=raw["gating"],
        baseline=raw["baseline"],
        rationale=raw["rationale"],
        margin_ref=raw.get("margin_ref"),
        min_value_ref=raw.get("min_value_ref"),
        reference_id=raw.get("reference_id"),
        exempt_candidates=tuple(raw.get("exempt_candidates", ())),
        final_audit_only=bool(raw.get("final_audit_only", False)),
    )


def parse_rules(doc: Mapping, *, path: Path | None = None, require_complete: bool = True) -> RuleSet:
    """Validate a rules document and build a :class:`RuleSet`.

    ``require_complete=True`` (the default) refuses a document that still has
    unset threshold slots. Callers that only want to *report* on the file - the
    comparison script in report mode, the freeze-readiness check, a test -- pass
    ``require_complete=False``; they then get a RuleSet whose
    :meth:`RuleSet.parameter` still raises for the slots that are unset.
    """
    if doc.get("schema") != SCHEMA_ID:
        raise RulesSchemaError(f"schema: expected {SCHEMA_ID!r}, got {doc.get('schema')!r}")
    _require(doc, "version", str, "$")
    _require(doc, "freeze", dict, "$")
    _require(doc, "parameters", dict, "$")
    _require(doc, "metrics", dict, "$")
    _require(doc, "rules", list, "$")
    _require(doc, "process", dict, "$")

    _validate_parameters(doc["parameters"])
    _validate_metrics(doc["metrics"])

    rs = RuleSet(doc=dict(doc), path=path)
    known_metrics = rs.metrics.keys()
    known_params = rs.parameters.keys()
    rs.rules = [_parse_rule(r, known_metrics, known_params) for r in doc["rules"]]
    ids = [r.id for r in rs.rules]
    if len(set(ids)) != len(ids):
        raise RulesSchemaError("rules: duplicate rule ids")

    _validate_floor(rs)

    selection = rs.selection
    primary = selection.get("primary_metric")
    if primary and primary not in rs.metrics:
        raise RulesSchemaError(f"selection.primary_metric {primary!r} is not in the metrics catalog")
    for metric in selection.get("tie_break", []):
        if metric not in rs.metrics:
            raise RulesSchemaError(f"selection.tie_break {metric!r} is not in the metrics catalog")

    if rs.frozen:
        _check_freeze_block(rs)

    if require_complete:
        slots = rs.unset_slots()
        if slots:
            raise UnsetThresholdError(
                f"{path or 'rules document'} still has {len(slots)} unset threshold slot(s); "
                "it cannot gate anything.\n"
                f"{describe_unset(slots)}\n"
                "  Each number above is a team decision that is recorded nowhere today "
                "(handoffs README section F.6). No default is applied on purpose.\n"
                "  Load with require_complete=False to inspect or report on the file instead."
            )
    return rs


def load_rules(path: str | Path, *, require_complete: bool = True) -> RuleSet:
    """Read and validate a rules file."""
    p = Path(path)
    doc = json.loads(p.read_text(encoding="utf-8"))
    return parse_rules(doc, path=p, require_complete=require_complete)


# --------------------------------------------------------------------------- #
# the freeze mechanism
# --------------------------------------------------------------------------- #


def _check_freeze_block(rs: RuleSet) -> None:
    """Internal consistency of a file that claims to be frozen."""
    fz = rs.freeze
    for key in ("at_commit", "on", "content_hash"):
        if not fz.get(key):
            raise FreezeViolationError(f"freeze.{key} must be set when freeze.frozen is true")
    if not fz.get("signed_off_by"):
        raise FreezeViolationError(
            "freeze.signed_off_by must name who agreed the rules before they were frozen"
        )
    readiness = rs.freeze_readiness()
    if readiness:
        raise FreezeViolationError(
            "a rules file cannot be frozen while anything is still unset or undecided:\n  - "
            + "\n  - ".join(readiness)
        )
    recomputed = content_hash(rs.doc)
    if recomputed != fz["content_hash"]:
        raise FreezeViolationError(
            "freeze.content_hash does not match the file's contents: it was edited after it was "
            f"frozen.\n  recorded   : {fz['content_hash']}\n  recomputed : {recomputed}\n"
            "  A change to frozen rules is a new `version` with a new hash and a new sign-off, "
            "never an in-place edit."
        )


def freeze(doc: Mapping, *, at_commit: str, on: str, signed_off_by: Sequence[str]) -> dict:
    """Return a frozen copy of ``doc``. Refuses while anything is unset.

    This is the only supported way to produce a frozen rules file, so the hash is
    always computed over the final contents.
    """
    rs = parse_rules(doc, require_complete=False)
    readiness = rs.freeze_readiness()
    if readiness:
        raise FreezeViolationError(
            "cannot freeze: still open:\n  - " + "\n  - ".join(readiness)
        )
    if not signed_off_by:
        raise FreezeViolationError("cannot freeze without naming who signed the rules off")
    out = json.loads(json.dumps(doc))
    out["freeze"] = {
        **out.get("freeze", {}),
        "frozen": True,
        "at_commit": at_commit,
        "on": on,
        "signed_off_by": list(signed_off_by),
        "content_hash": None,
    }
    out["freeze"]["content_hash"] = content_hash(out)
    parse_rules(out, require_complete=True)  # fails loudly if we produced something invalid
    return out


def _git(args: Sequence[str], cwd: Path) -> tuple[int, str]:
    try:
        p = subprocess.run(
            ["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError) as exc:  # git missing, not a checkout, ...
        return 127, str(exc)
    return p.returncode, (p.stdout or p.stderr).strip()


def verify_freeze(rs: RuleSet, *, repo_root: str | Path | None = None) -> dict:
    """Check a frozen rules file against the file system and git history.

    Returns a status dict rather than a bare bool so a caller can tell "verified"
    from "could not be verified here" (no git, shallow clone, exported tarball).
    An unverifiable ancestry is reported as ``"unverified"``, never as a pass.
    """
    status: dict[str, Any] = {
        "version": rs.version,
        "frozen": rs.frozen,
        "content_hash": rs.freeze.get("content_hash"),
        "content_hash_ok": None,
        "ancestry": "n/a",
        "freeze_readiness": rs.freeze_readiness(),
    }
    if not rs.frozen:
        status["detail"] = (
            "rules are not frozen yet; still open: " + "; ".join(rs.freeze_readiness())
            if rs.freeze_readiness()
            else "rules are not frozen yet"
        )
        return status

    _check_freeze_block(rs)  # raises on a hash mismatch or a frozen-but-unset file
    status["content_hash_ok"] = True

    root = Path(repo_root) if repo_root else (rs.path.parent if rs.path else Path.cwd())
    code, out = _git(["rev-parse", "--is-inside-work-tree"], root)
    if code != 0 or out != "true":
        status["ancestry"] = "unverified"
        status["detail"] = f"not a git checkout at {root}; could not verify freeze.at_commit"
        return status
    sha = rs.freeze["at_commit"]
    code, out = _git(["cat-file", "-e", f"{sha}^{{commit}}"], root)
    if code != 0:
        # A shallow clone or an export legitimately lacks the commit; that is not
        # evidence of tampering, so it is reported as unverified, never as a pass.
        status["ancestry"] = "unverified"
        status["detail"] = (
            f"freeze.at_commit {sha!r} is not present in the repository at {root} "
            "(shallow clone or export?), so its ancestry could not be checked"
        )
        return status
    code, out = _git(["merge-base", "--is-ancestor", sha, "HEAD"], root)
    if code == 0:
        status["ancestry"] = "ok"
        return status
    status["ancestry"] = "failed"
    raise FreezeViolationError(
        f"freeze.at_commit {sha!r} is not an ancestor of HEAD: these rules were not frozen on "
        "this history, so a run here cannot claim to use them."
        + (f"\n  git: {out}" if code not in (0, 1) else "")
    )


# --------------------------------------------------------------------------- #
# provenance: how a later run proves which rules it used
# --------------------------------------------------------------------------- #


def provenance(rs: RuleSet) -> dict:
    """The block every report embeds so its rules can be identified later."""
    return {
        "path": str(rs.path) if rs.path else None,
        "version": rs.version,
        "frozen": rs.frozen,
        "frozen_at": rs.freeze.get("at_commit"),
        "frozen_on": rs.freeze.get("on"),
        "content_hash": content_hash(rs.doc),
        "recorded_content_hash": rs.freeze.get("content_hash"),
    }


def check_provenance(recorded: Mapping, rs: RuleSet) -> None:
    """Fail if a recorded report was produced under different rules than ``rs``.

    This is what makes a silent edit after the freeze fail: the committed
    comparison carries the hash it ran under, and this compares it with the live
    file.
    """
    live = provenance(rs)
    if recorded.get("version") != live["version"]:
        raise FreezeViolationError(
            f"recorded rules version {recorded.get('version')!r} != live {live['version']!r}"
        )
    if recorded.get("content_hash") != live["content_hash"]:
        raise FreezeViolationError(
            "the rules file has changed since this result was recorded.\n"
            f"  recorded : {recorded.get('content_hash')}\n  live     : {live['content_hash']}\n"
            "  Either the result is stale, or frozen rules were edited in place."
        )


# --------------------------------------------------------------------------- #
# evaluation
# --------------------------------------------------------------------------- #


def flatten_metrics(metrics: Mapping, prefix: str = "") -> dict[str, float]:
    """Flatten a nested metrics mapping into dotted keys."""
    out: dict[str, float] = {}
    for key, value in metrics.items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, Mapping):
            out.update(flatten_metrics(value, name))
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            out[name] = float(value)
    return out


def guard_split(rs: RuleSet, split: str, *, final_audit: bool) -> None:
    """Refuse to score the held-out split outside the final audit.

    "Held-out confirmation happens once, at the final audit" (KAN-64) and "tune
    prompts and rules on dev only" (split_v1.json) are enforced here rather than
    left to discipline. The refusal is logged so it shows up in CI output.
    """
    if split not in SPLITS:
        raise RulesSchemaError(f"unknown split {split!r}; expected one of {SPLITS}")
    if split != "test":
        return
    problems = []
    if not final_audit:
        problems.append("the run is not tagged as the final audit (--final-audit)")
    if not rs.frozen:
        problems.append(f"the rules file ({rs.version}) is not frozen")
    if problems:
        msg = (
            "refusing to score the held-out test split: "
            + "; and ".join(problems)
            + ".\n  The test split is scored once, at the final audit (KAN-118). Compare "
            "candidates on dev."
        )
        log.warning("split guard refused a test-split evaluation: %s", "; ".join(problems))
        raise SplitGuardError(msg)


def evaluate(
    candidate: Mapping,
    rs: RuleSet,
    *,
    split: str = "dev",
    baseline_values: Mapping[str, Mapping[str, float]] | None = None,
    final_audit: bool = False,
) -> dict:
    """Run every rule for ``split`` against one candidate's metrics.

    ``candidate`` is a metrics-only record (see evals/results/README.md): no
    recording text ever reaches this function.
    """
    guard_split(rs, split, final_audit=final_audit)

    cid = candidate.get("candidate_id") or "<unnamed candidate>"
    if candidate.get("split") not in (None, split):
        raise RulesError(
            f"candidate {cid!r} was scored on split {candidate['split']!r} but is being compared "
            f"on {split!r}. Mixing splits would make the table meaningless."
        )
    values = flatten_metrics(candidate.get("metrics", {}))
    checks: list[Check] = []
    for rule in rs.rules_for(split):
        if rule.final_audit_only and not final_audit:
            continue
        if cid in rule.exempt_candidates:
            checks.append(
                Check(
                    rule.id,
                    rule.metric,
                    rule.split,
                    rule.gating,
                    EXEMPT,
                    value=values.get(rule.metric),
                    detail=f"{cid} is the baseline for this rule; it cannot beat itself by a margin",
                )
            )
            continue
        value = values.get(rule.metric)
        if value is None:
            checks.append(
                Check(
                    rule.id,
                    rule.metric,
                    rule.split,
                    rule.gating,
                    NA,
                    detail=f"candidate produced no {rule.metric!r}",
                )
            )
            continue
        op, threshold, base, margin = rs.resolve_threshold(rule, baseline_values=baseline_values)
        ok = value >= threshold if op == ">=" else value <= threshold
        checks.append(
            Check(
                rule.id,
                rule.metric,
                rule.split,
                rule.gating,
                PASS if ok else FAIL,
                value=value,
                threshold=threshold,
                op=op,
                baseline_value=base,
                margin=margin,
            )
        )

    missing = list(candidate.get("missing_sessions", ()))
    gating = [c for c in checks if c.gating]
    verdict = PASS
    if missing:
        verdict = FAIL
    elif any(c.status == FAIL for c in gating):
        verdict = FAIL
    elif any(c.status == NA for c in gating):
        verdict = FAIL  # a gated metric a candidate did not produce is not a pass
    elif not [c for c in gating if c.status == PASS]:
        verdict = NA  # nothing was actually gated (e.g. the floor candidate)

    return {
        "candidate_id": cid,
        "split": split,
        "verdict": verdict,
        "missing_sessions": missing,
        "checks": [c.to_dict() for c in checks],
        "rules": provenance(rs),
    }
