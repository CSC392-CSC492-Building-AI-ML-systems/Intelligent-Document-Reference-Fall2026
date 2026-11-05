import pytest

from search.index import Index, match_query
from search.records import Record


def record(rid, text, **metadata):
    return Record(id=rid, source="terminal_event", text=text, metadata=metadata)


def test_secret_records_are_never_stored():
    index = Index()
    stored = index.add([record("a", "psql ALTER ROLE app PASSWORD hunter", tags=["secret"]),
                        record("b", "psql CREATE ROLE app", tags=[])])
    assert stored == 1
    assert [h.record_id for h in index.search("ROLE app PASSWORD hunter", k=10)] == ["b"]


def test_adding_the_same_id_replaces_the_record():
    index = Index()
    index.add([record("a", "nginx restart failed")])
    index.add([record("a", "postgres reload worked")])
    assert index.search("nginx") == []
    assert [h.record_id for h in index.search("postgres")] == ["a"]


def test_punctuation_in_queries_is_safe():
    assert match_query('scram-sha-256 "quoted" (x) AND:') == '"scram" OR "sha" OR "256" OR "quoted" OR "x" OR "and"'
    index = Index()
    index.add([record("a", "local all all scram-sha-256")])
    assert [h.record_id for h in index.search("scram-sha-256")] == ["a"]
    assert index.search("!!! ...") == []


def test_unknown_filters_are_an_error():
    with pytest.raises(ValueError):
        Index().search("x", filters={"sesion_id": "typo"})


def test_path_prefix_filter():
    index = Index()
    index.add([Record(id="e1", source="file_edit", text="edit nginx conf", metadata={"path": "/etc/nginx/a.conf"}),
               Record(id="e2", source="file_edit", text="edit nginx conf", metadata={"path": "/srv/nginx/b.conf"})])
    assert [h.record_id for h in index.search("nginx", filters={"path_prefix": "/etc/"})] == ["e1"]
