"""KAN-105 pilot labelling: packet, form validation and the agreement scorer."""
import csv
import json
from pathlib import Path

import pytest

# pilot_packet puts the repo root on sys.path, so contracts imports from understanding/ too.
from tagging.data import pilot_agreement as pa
from tagging.data import pilot_packet as pp
from tagging.score import agreement, cohen_kappa

from contracts.annotation_v1 import command_order  # noqa: E402
from contracts.events import read_session  # noqa: E402

PACKET = pp.DEFAULT_PACKET
DEMO = pp.DEFAULT_DEMO


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_rows(path, rows):
    Path(path).write_text(pp.csv_text(rows), encoding="utf-8")
    return Path(path)


def filled(tmp_path, name, mutate=None):
    """A complete, valid form under a human handle (built from the synthetic A labels)."""
    rows, _ = pp.synthetic_rows()
    rows = [dict(r, labeller=name) for r in rows]
    if mutate:
        mutate(rows)
    return write_rows(tmp_path / f"labels_{name}.csv", rows)


# --- packet ---------------------------------------------------------------------


def test_selection_is_3_to_5_synthetic_excerpts():
    m = pp.manifest()
    assert 3 <= m["n_excerpts"] <= 5
    assert all(e["consent"] == "synthetic" for e in m["excerpts"])
    assert m["n_units"] == sum(len(e["units"]) for e in m["excerpts"]) == 25


def test_units_are_annotation_standard_idx_order():
    for e in pp.manifest()["excerpts"]:
        _, events = read_session(pp.REPO_ROOT / e["source"])
        order = command_order(events)
        assert e["units"] == [[i, f"{e['recording_id']}#{cid}"] for i, cid in enumerate(order)]
        assert e["sha256"] == pp.sha256_file(pp.REPO_ROOT / e["source"])


def test_committed_packet_matches_a_fresh_build(tmp_path):
    written = pp.build_packet(tmp_path)
    names = sorted(p.name for p in written)
    assert names == sorted(p.name for p in PACKET.iterdir() if not p.name.startswith("."))
    for p in written:
        assert p.read_bytes() == (PACKET / p.name).read_bytes(), f"{p.name} is stale: rerun pilot_packet build"


def test_worksheets_hide_the_mock_model_annotations():
    goals = set()
    for sid, _ in pp.EXCERPTS:
        _, events = read_session(pp.session_path(sid))
        goals |= {e["goal"] for e in events if e["type"] == "annotation"}
    assert goals
    for sheet in PACKET.glob("excerpt_*.md"):
        text = sheet.read_text(encoding="utf-8")
        assert "mock-model" not in text
        assert not [g for g in goals if g in text], sheet.name
    for form in PACKET.glob("labels_*.csv"):
        rows = read_rows(form)
        assert all(not r[c] for r in rows for c in pp.LABEL_COLUMNS)
        assert {r["labeller"] for r in rows} == {pp.NAME_PLACEHOLDER}


def test_worksheet_shows_every_command_output_and_edit():
    x = pp.load_excerpt("mock-docker-build")
    text = pp.render_worksheet(2, 4, x)
    for u in x["units"]:
        assert f"$ {u['command']['command']}" in text
    assert "+RUN pip install -r requirements.txt" in text  # the file_edit diff under `vim Dockerfile`
    assert "exit code **1**" in text


def test_fence_survives_backticks_in_output():
    fenced = pp._fence("a\n```\nb")
    assert fenced.startswith("````\n") and fenced.endswith("\n````")


def test_build_rejects_bad_handles(tmp_path):
    for bad in (["jack"], ["jack", "jack"], ["jack", "../x"], ["a b", "c"]):
        with pytest.raises(ValueError):
            pp.build_packet(tmp_path, bad)


def test_named_handles_name_the_forms(tmp_path):
    pp.build_packet(tmp_path, ["jack", "sam"])
    assert (tmp_path / "labels_jack.csv").exists() and (tmp_path / "labels_sam.csv").exists()
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "labels_jack.csv tagging/data/pilot_packet/labels_sam.csv" in readme


def test_instructions_list_every_schema_value():
    readme = (PACKET / "README.md").read_text(encoding="utf-8")
    props = pp.schema()["properties"]
    for field in ("result", "mistake"):
        for v in props[field]["enum"]:
            assert f"`{v}`" in readme


# --- validation ------------------------------------------------------------------


def test_blank_template_is_not_ready():
    v = pa.validate_form(PACKET / "labels_A.csv")
    assert not v["ready"]
    assert v["n_unfilled"] == v["n_expected"] == 25
    assert any("labeller column" in e for e in v["errors"])


def test_complete_form_is_ready(tmp_path):
    v = pa.validate_form(filled(tmp_path, "alice"))
    assert v["ready"], v
    assert v["labeller"] == "alice"


def test_cells_are_trimmed_and_tool_lowercased(tmp_path):
    def shout(rows):
        rows[1]["tool"] = "  CAT "
        rows[1]["result"] = "Success"
    path = filled(tmp_path, "alice", shout)
    records, _ = pa.read_form(path)
    assert (records[1]["tool"], records[1]["result"]) == ("cat", "success")
    assert pa.validate_form(path)["ready"]


@pytest.mark.parametrize("mutate, expect", [
    (lambda rows: rows[0].update(result="done"), "result"),
    (lambda rows: rows[0].update(mistake="syntax"), "mistake"),
    (lambda rows: rows[0].update(tool="sudo vim"), "tool"),
    (lambda rows: rows[2].update(event_id="mock-nginx-port#c1"), "do not edit"),
    (lambda rows: rows.pop(), "rows missing"),
    (lambda rows: rows.append(dict(rows[0])), "rows repeated"),
    (lambda rows: rows[3].update(labeller="bob"), "labeller column"),
    (lambda rows: rows[0].update(idx="first"), "not a number"),
    (lambda rows: rows.append(dict(rows[0], idx="99")), "not a row of this packet"),
])
def test_validation_catches(tmp_path, mutate, expect):
    v = pa.validate_form(filled(tmp_path, "alice", mutate))
    assert not v["ready"]
    assert any(expect in e for e in v["errors"]), v["errors"]


def test_partly_filled_row_is_reported_as_todo(tmp_path):
    v = pa.validate_form(filled(tmp_path, "alice", lambda rows: rows[4].update(goal="")))
    assert not v["ready"] and v["unfilled"] == ["line 6 (mock-nginx-port#4): fill goal"]


def test_form_without_the_packet_columns_is_rejected(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("idx,tool\n0,cd\n", encoding="utf-8")
    v = pa.validate_form(path)
    assert not v["ready"] and "missing columns" in v["errors"][0]


# --- agreement -------------------------------------------------------------------


def test_kappa_comes_from_tagging_score(tmp_path):
    a = filled(tmp_path, "alice")
    b = filled(tmp_path, "bob", lambda rows: [r.update(mistake="other") for r in rows[:6]])
    report = pa.build_report(a, b)
    ra, _ = pa.read_form(a)
    rb, _ = pa.read_form(b)
    expected = agreement(ra, rb)
    for field, entry in expected["fields"].items():
        assert report["agreement"]["fields"][field]["kappa"] == entry["kappa"]
        assert report["agreement"]["fields"][field]["raw_agreement"] == entry["raw_agreement"]


def test_two_named_people_make_a_valid_report(tmp_path):
    a = filled(tmp_path, "alice")
    b = filled(tmp_path, "bob", lambda rows: rows[0].update(result="unknown"))
    report = pa.build_report(a, b)
    assert report["validity"]["valid_as_inter_annotator_agreement"], report["validity"]
    assert report["agreement"]["fields"]["tool"]["kappa"] == 1.0
    assert report["disagreements"] == [{
        "event_id": "mock-nginx-port#c1", "idx": 0, "command": "cd /etc/nginx/sites-available",
        "field": "result", "a": "success", "b": "unknown", "note_a": "", "note_b": "",
    }]


@pytest.mark.parametrize("case, problem", [
    ("same_person", "same labeller"),
    ("synthetic", "machine-made"),
    ("unfilled", "not READY"),
])
def test_invalid_pairs_are_scored_but_flagged(tmp_path, case, problem):
    a = filled(tmp_path, "alice")
    if case == "same_person":
        b = write_rows(tmp_path / "again.csv", read_rows(a)[::-1])  # same labels, other order
    elif case == "synthetic":
        b = filled(tmp_path, pp.SYNTHETIC_PREFIX + "_B")
    else:
        b = PACKET / "labels_B.csv"
    report = pa.build_report(a, b)
    v = report["validity"]
    assert not v["valid_as_inter_annotator_agreement"]
    assert v["statement"].startswith("NOT A MEASUREMENT")
    assert any(problem in p for p in v["blocking_problems"]), v["blocking_problems"]


def test_byte_identical_forms_are_flagged(tmp_path):
    a = filled(tmp_path, "alice")
    b = tmp_path / "copy.csv"
    b.write_bytes(a.read_bytes())
    assert "the two forms are byte-identical" in pa.build_report(a, b)["validity"]["blocking_problems"]


def test_per_tag_specific_agreement_by_hand():
    xs = ["none", "none", "none", "typo"]
    ys = ["none", "none", "typo", "typo"]
    pairs = [({"tool": "x", "result": "success", "mistake": x}, {"tool": "x", "result": "success", "mistake": y})
             for x, y in zip(xs, ys)]
    tags = pa.per_tag(pairs)["mistake"]
    assert tags["none"] == {"a": 3, "b": 2, "both": 2, "specific_agreement": 0.8}
    assert tags["typo"] == {"a": 1, "b": 2, "both": 1, "specific_agreement": round(2 / 3, 4)}


def test_pabak_by_hand():
    pairs = [({"tool": "a", "result": "success", "mistake": "none"},
              {"tool": "b", "result": "success" if i < 3 else "failure", "mistake": "none"}) for i in range(4)]
    out = pa.pabak(pairs)
    assert out["tool"] is None  # open vocabulary
    assert out["result"] == round((4 * 0.75 - 1) / 3, 4)  # 4 result values in the schema
    assert out["mistake"] == 1.0


def test_leave_one_excerpt_out_by_hand():
    pairs = []
    for rec, xs, ys in (("r1", ["s", "f"], ["s", "f"]), ("r2", ["s", "f"], ["f", "s"])):
        for x, y in zip(xs, ys):
            pairs.append(({"recording_id": rec, "tool": x, "result": x, "mistake": x},
                          {"recording_id": rec, "tool": y, "result": y, "mistake": y}))
    loo = pa.leave_one_out(pairs)["result"]
    assert loo["without"] == {"r1": cohen_kappa(["s", "f"], ["f", "s"]), "r2": 1.0}
    assert loo["range"] == [-1.0, 1.0]


# --- synthetic demo ----------------------------------------------------------------


def test_committed_synthetic_demo_is_current_and_marked(tmp_path):
    pp.build_synthetic_demo(tmp_path)
    for name in ("labels_SYNTHETIC_A.csv", "labels_SYNTHETIC_B.csv", "README.md"):
        assert (tmp_path / name).read_bytes() == (DEMO / name).read_bytes(), name
    committed = json.loads((DEMO / "report_SYNTHETIC.json").read_text(encoding="utf-8"))
    assert committed == pa.build_report(DEMO / "labels_SYNTHETIC_A.csv", DEMO / "labels_SYNTHETIC_B.csv")
    assert committed["validity"]["valid_as_inter_annotator_agreement"] is False
    assert all(n.startswith(pp.SYNTHETIC_PREFIX) for n in committed["labellers"].values())
    assert "not a labelling result" in (DEMO / "README.md").read_text(encoding="utf-8")


def test_synthetic_a_is_the_mock_model_tags():
    a_rows, b_rows = pp.synthetic_rows()
    by = {r["event_id"]: r for r in a_rows}
    assert (by["mock-nginx-port#c4"]["result"], by["mock-nginx-port#c4"]["mistake"]) == ("partial", "typo")
    assert by["mock-python-venv#c2"]["mistake"] == "environment"
    assert len(a_rows) == len(b_rows) == 25 and a_rows != b_rows


# --- CLI ---------------------------------------------------------------------------


def test_cli_exit_codes(tmp_path, capsys):
    assert pa.main(["validate", str(PACKET / "labels_A.csv")]) == 2
    assert "NOT READY" in capsys.readouterr().out
    a, b = filled(tmp_path, "alice"), filled(tmp_path, "bob")
    assert pa.main(["validate", str(a)]) == 0
    out = tmp_path / "r.json"
    assert pa.main(["score", str(a), str(b), "--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["validity"]["valid_as_inter_annotator_agreement"]
    assert pa.main(["score", str(DEMO / "labels_SYNTHETIC_A.csv"), str(DEMO / "labels_SYNTHETIC_B.csv")]) == 2
    assert "NOT A MEASUREMENT OF HUMAN AGREEMENT" in capsys.readouterr().out


# --- review fixes (PR #87) ------------------------------------------------------------


def test_labeller_handles_compare_case_and_space_insensitively(tmp_path):
    a = filled(tmp_path, "Alice")
    rows = read_rows(a)
    for r in rows:
        r["labeller"] = "alice "  # trailing space survives in the raw CSV
    rows[0]["result"] = "unknown"
    b = write_rows(tmp_path / "second_form.csv", rows)  # macOS paths are case-insensitive
    problems = pa.build_report(a, b)["validity"]["blocking_problems"]
    assert any("same labeller" in p for p in problems), problems


def test_check_validity_casefolds_handles_directly():
    v = {"ready": True, "path": "x", "labeller": "Alice"}
    w = {"ready": True, "path": "y", "labeller": " alice "}
    out = pa.check_validity(v, w, [], [], Path(__file__), Path(pp.__file__))
    assert any("same labeller" in p for p in out["blocking_problems"]), out


def test_synthetic_prefix_is_case_insensitive(tmp_path):
    a = filled(tmp_path, "alice")
    b = filled(tmp_path, pp.SYNTHETIC_PREFIX.lower() + "_b")
    problems = pa.build_report(a, b)["validity"]["blocking_problems"]
    assert any("machine-made" in p for p in problems), problems


def test_copied_labels_warn_even_when_not_byte_identical(tmp_path, capsys):
    a = filled(tmp_path, "alice")
    rows = [dict(r, labeller="bob") for r in read_rows(a)][::-1]  # same cells, other order and name
    b = write_rows(tmp_path / "labels_bob.csv", rows)
    report = pa.build_report(a, b)
    assert report["validity"]["valid_as_inter_annotator_agreement"]  # a warning, not a block
    assert any("every scored cell" in w for w in report["warnings"]), report.get("warnings")
    pa.main(["score", str(a), str(b)])
    assert "every scored cell" in capsys.readouterr().out


def test_no_copy_warning_when_forms_differ(tmp_path):
    a = filled(tmp_path, "alice")
    b = filled(tmp_path, "bob", lambda rows: rows[0].update(result="unknown"))
    assert "warnings" not in pa.build_report(a, b)


def test_instructions_ask_for_each_labellers_own_handle():
    readme = (PACKET / "README.md").read_text(encoding="utf-8")
    assert "your own short handle (e.g. `jack`)" in readme
    assert "same short handle" not in readme


def test_instructions_do_not_list_model_replies_twice():
    readme = (PACKET / "README.md").read_text(encoding="utf-8")
    assert "model_replies.jsonl" not in readme
    assert "`data/samples/schema_v1_sessions/`" in readme


def test_leave_one_out_with_one_excerpt_is_n_a(tmp_path):
    pairs = [({"recording_id": "r1", "tool": x, "result": x, "mistake": x},
              {"recording_id": "r1", "tool": y, "result": y, "mistake": y})
             for x, y in (("s", "s"), ("f", "s"))]
    loo = pa.leave_one_out(pairs)["result"]
    assert loo["without"] == {"r1": None}
    assert loo["range"] is None


def test_report_prints_n_a_for_one_excerpt(tmp_path):
    def only_first(rows):
        rows[:] = [r for r in rows if r["recording_id"] == "mock-nginx-port"]
    a = filled(tmp_path, "alice", only_first)
    b = filled(tmp_path, "bob", lambda rows: (only_first(rows), rows[0].update(result="unknown")))
    text = pa.format_report(pa.build_report(a, b))
    result_line = next(l for l in text.splitlines() if l.startswith("result "))
    assert result_line.rstrip().endswith("n/a"), result_line
    assert "0.000, 0.000" not in text
