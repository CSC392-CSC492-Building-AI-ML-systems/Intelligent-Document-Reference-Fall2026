import pytest

from search.embed import HashEmbedder
from search.index import Index, match_query, words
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
    assert match_query('scram-sha-256 "quoted" (x) NEAR:') == '"scram" OR "sha" OR "256" OR "quoted" OR "x" OR "near"'
    index = Index()
    index.add([record("a", "local all all scram-sha-256")])
    assert [h.record_id for h in index.search("scram-sha-256")] == ["a"]
    assert index.search("!!! ...") == []


def test_words_split_like_the_keyword_index_does():
    assert words("shipping_rates.csv PG_HBA-conf") == ["shipping", "rates", "csv", "pg", "hba", "conf"]
    index = Index()
    index.add([record("a", "edit shipping_rates.csv")])
    assert [h.record_id for h in index.search("shipping rates")] == ["a"]


def test_keyword_search_leaves_out_stopwords_unless_nothing_else_is_left():
    assert match_query("how did we set up TLS for nginx?") == '"set" OR "tls" OR "nginx"'
    assert match_query("how did we") == '"how" OR "did" OR "we"'


def test_unknown_filters_are_an_error():
    with pytest.raises(ValueError):
        Index().search("x", filters={"sesion_id": "typo"})


def test_filters_apply_before_the_vector_step():
    """Filtering after it would lose the event: all 60 documents are closer to the query."""
    index = Index(embedder=HashEmbedder())
    index.add([Record(id=f"d{n}", source="document", text="alpha beta", metadata={}) for n in range(60)])
    index.add([record("event", "gamma delta")])
    assert [h.record_id for h in index.search("alpha beta", sources=["terminal_event"], k=5)] == ["event"]


def test_path_prefix_filter():
    index = Index()
    index.add([Record(id="e1", source="file_edit", text="edit nginx conf", metadata={"path": "/etc/nginx/a.conf"}),
               Record(id="e2", source="file_edit", text="edit nginx conf", metadata={"path": "/srv/nginx/b.conf"})])
    assert [h.record_id for h in index.search("nginx", filters={"path_prefix": "/etc/"})] == ["e1"]
