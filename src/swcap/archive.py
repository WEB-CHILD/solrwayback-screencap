"""A small client for the parts of the SolrWayback API this tool needs.

Everything goes through SolrWayback itself, so the only setting a user needs is
the base URL of their instance (for example http://localhost:8080/solrwayback).
"""

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE = "http://localhost:8080/solrwayback"
ENV_VAR = "SOLRWAYBACK_URL"


def normalise_url(url):
    """Normalise a URL the way SolrWayback's url_norm field stores it.

    url_norm is lowercase, always http, has no leading "www." and no default
    port, and a bare host gets a trailing slash.
    """
    url = url.strip()
    if "://" not in url:
        url = "http://" + url
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = parts.port
    netloc = host if port in (None, 80, 443) else f"{host}:{port}"
    query = f"?{parts.query}" if parts.query else ""
    return f"http://{netloc}{parts.path or '/'}{query}".lower()


def solr_phrase(text):
    """Quote text as a Solr phrase."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


class SolrWayback:
    def __init__(self, base):
        self.base = base.rstrip("/")

    def get(self, path, params=None, timeout=180):
        url = f"{self.base}/services/{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params, doseq=True)
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.read()

    def check(self):
        """Fail early, with a helpful message, if the base URL is wrong.

        A base URL without the /solrwayback path is a common slip, so that is
        tried as well before giving up.
        """
        for base in (self.base, self.base + "/solrwayback"):
            try:
                SolrWayback(base).get("frontend/solr/search/results/",
                                      {"query": "id:none", "start": 0}, timeout=30)
            except urllib.error.HTTPError:
                continue
            except (urllib.error.URLError, OSError) as exc:
                sys.exit(f"Could not reach SolrWayback at {self.base} ({exc}).\n"
                         f"Is it running? Set the address with --solrwayback or ${ENV_VAR}.")
            if base != self.base:
                print(f"Using {base} (added /solrwayback to the base URL)", file=sys.stderr)
                self.base = base
            return
        sys.exit(f"{self.base} answered, but not like SolrWayback.\n"
                 f"The base URL usually ends in /solrwayback, "
                 f"for example {DEFAULT_BASE}.")

    def search(self, query, sort="crawl_date asc"):
        """Every document matching a query, paged through SolrWayback's search.

        SolrWayback returns 20 documents a page. The result is checked against
        Solr's count, because a short result is otherwise easy to miss.
        """
        docs, seen, start, found = [], set(), 0, None
        while found is None or start < found:
            data = json.loads(self.get("frontend/solr/search/results/", {
                "query": query, "start": start, "sort": sort, "grouping": "false"}))
            found = data["response"]["numFound"]
            page = data["response"]["docs"]
            if not page:
                break
            for doc in page:
                if doc["id"] not in seen:
                    seen.add(doc["id"])
                    docs.append(doc)
            start += len(page)
        if len(docs) != found:
            sys.exit(f"SolrWayback returned {len(docs)} of {found} documents, stopping.")
        return docs

    def timestamps_for_page(self, source_file_path, offset):
        return json.loads(self.get("timestampsforpage", {
            "source_file_path": source_file_path, "offset": offset}))

    def download_raw(self, source_file_path, offset):
        return self.get("downloadRaw", {
            "source_file_path": source_file_path, "offset": offset})

    def playback_url(self, wayback_date, url):
        return f"{self.base}/services/web/{wayback_date}/{url}"
