from swcap.archive import normalise_url, solr_phrase
from swcap.rendering import archive_url, inject_ruffle
from swcap.scoring import bare, capture_query, combine, shortlist

BASE = "http://localhost:8080/solrwayback"


def test_normalise_url_matches_url_norm():
    assert normalise_url("https://www.Example.com") == "http://example.com/"
    assert normalise_url("example.com/Path/Page.HTML") == "http://example.com/path/page.html"
    assert normalise_url("http://example.com:80/") == "http://example.com/"
    assert normalise_url("http://example.com:8000/a?B=1") == "http://example.com:8000/a?b=1"


def test_solr_phrase_escapes_quotes():
    assert solr_phrase('a"b\\c') == '"a\\"b\\\\c"'


def test_capture_query_year_range():
    q = capture_query("www.example.com", 2001, None)
    assert 'url_norm:"http://example.com/"' in q
    assert "crawl_year:[2001 TO *]" in q
    assert "crawl_year" not in capture_query("example.com")


def test_bare():
    assert bare("HTTP://Example.com:80/a/b.swf?x=1") == "example.com/a/b.swf"


def row(date, score):
    return {"year": date[:4], "wayback_date": date, "score": score}


def test_shortlist_spreads_picks_and_fills_sparse_years():
    rows = [row("20010101000000", 0.9), row("20010105000000", 0.8),
            row("20010601000000", 0.5), row("20020101000000", 0.7)]
    picks = shortlist(rows, per_year=2, min_gap=30)
    assert [p["wayback_date"] for p in picks if p["year"] == "2001"] == \
        ["20010101000000", "20010601000000"]
    assert [p["label"] for p in picks if p["year"] == "2002"] == ["2002_1_20020101000000"]

    tight = shortlist(rows[:2], per_year=2, min_gap=30)
    assert len(tight) == 2  # Too close together, but the slot is still filled.


def test_inject_ruffle_keeps_bytes_and_encoding():
    page = "<HTML><HEAD><meta charset=euc-kr>본문".encode("euc-kr")
    out = inject_ruffle(page)
    assert out.startswith(b"<HTML><HEAD><script>")
    assert out.endswith("본문".encode("euc-kr"))
    assert inject_ruffle(b"<p>no head</p>").endswith(b"<p>no head</p>")


def test_archive_url():
    date, origin = "20030101000000", "http://example.com"
    assert archive_url(BASE, date, origin, "http://other.org/x.gif") == \
        f"{BASE}/services/web/{date}/http://other.org/x.gif"
    # Root-relative links resolve against SolrWayback's host and are sent back.
    assert archive_url(BASE, date, origin, "http://localhost:8080/img/a.gif?b=1") == \
        f"{BASE}/services/web/{date}/http://example.com/img/a.gif?b=1"
    playback = f"{BASE}/services/web/{date}/http://example.com/"
    assert archive_url(BASE, date, origin, playback) == playback


def test_page_without_flash_gets_no_free_points():
    assert combine(0, 0, None) == 0
    assert abs(combine(1, 1, None) - 1) < 1e-9
    assert abs(combine(0.8, 0.6, None) - 0.725) < 1e-9
    assert abs(combine(0.8, 0.6, 1) - 0.78) < 1e-9
    assert abs(combine(0.8, 0.6, 0) - 0.58) < 1e-9
