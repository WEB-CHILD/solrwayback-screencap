"""Score every archived capture of a page and shortlist the best per year.

Nothing is rendered here. Each capture is scored from SolrWayback's own record
of which page resources were harvested and how far their crawl dates are from
the page's crawl date:

    score = 0.5 x share of resources found
          + 0.3 x share of resources crawled within 30 days of the page
          + 0.2 x share of referenced Flash files found

A page that references no Flash has no Flash share to measure, so that weight is
divided between the other two in the same 5:3 proportion:

    score = 0.625 x share found + 0.375 x share within 30 days
"""

import collections
import csv
import re
import statistics
import sys

from .archive import normalise_url, solr_phrase

SWF_REF = re.compile(rb"""[^\s"'<>()=]+\.swf""", re.I)
DAY_MS = 86_400_000

FIELDS = ["year", "wayback_date", "url", "title", "score", "resources_found",
          "not_harvested", "found_share", "within_30d_share", "median_gap_days",
          "max_gap_days", "swf_refs", "swf_found", "source_file_path",
          "source_file_offset"]


def capture_query(url, first_year=None, last_year=None):
    """Solr query for every HTTP 200 HTML capture of one URL."""
    query = (f"url_norm:{solr_phrase(normalise_url(url))} AND status_code:200 "
             f"AND content_type_norm:html")
    if first_year or last_year:
        query += f" AND crawl_year:[{first_year or '*'} TO {last_year or '*'}]"
    return query


def bare(url):
    """Compare URLs without scheme, default port, query or case differences."""
    return re.sub(r"^https?://", "", url.lower()).replace(":80/", "/").split("?")[0]


def combine(found_share, within_30d, swf_share):
    """Weighted score; swf_share is None when the page references no Flash."""
    if swf_share is None:
        return 0.625 * found_share + 0.375 * within_30d
    return 0.5 * found_share + 0.3 * within_30d + 0.2 * swf_share


def score_capture(sw, doc):
    page = sw.timestamps_for_page(doc["source_file_path"], doc["source_file_offset"])
    raw = sw.download_raw(doc["source_file_path"], doc["source_file_offset"])

    resources = page["resources"]
    missing = page["notHarvested"]
    gaps = [abs(r["crawlTime"] - page["pageCrawlDate"]) / DAY_MS for r in resources]
    total = len(resources) + len(missing)
    found_share = len(resources) / total if total else 0
    within_30d = sum(g <= 30 for g in gaps) / total if total else 0

    harvested = {bare(r["url"]) for r in resources}
    swfs = {ref.decode("latin-1") for ref in SWF_REF.findall(raw)}
    swf_found = sum(any(h.endswith(bare(s).lstrip("./")) for h in harvested)
                    for s in swfs)

    score = combine(found_share, within_30d, swf_found / len(swfs) if swfs else None)
    return {
        "year": str(doc["wayback_date"])[:4],
        "wayback_date": doc["wayback_date"],
        "url": doc["url"],
        "title": doc.get("title", ""),
        "score": round(score, 4),
        "resources_found": len(resources),
        "not_harvested": len(missing),
        "found_share": round(found_share, 3),
        "within_30d_share": round(within_30d, 3),
        "median_gap_days": round(statistics.median(gaps), 1) if gaps else "",
        "max_gap_days": round(max(gaps), 1) if gaps else "",
        "swf_refs": len(swfs),
        "swf_found": swf_found,
        "source_file_path": doc["source_file_path"],
        "source_file_offset": doc["source_file_offset"],
    }


def to_day(wayback_date):
    """Approximate day number, good enough for spacing captures apart."""
    s = str(wayback_date)
    return int(s[:4]) * 365 + int(s[4:6]) * 30 + int(s[6:8])


def shortlist(rows, per_year, min_gap):
    """Best captures per year, spread out so they are not near-duplicates."""
    chosen = []
    by_year = collections.defaultdict(list)
    for row in rows:
        by_year[row["year"]].append(row)
    for year in sorted(by_year):
        ranked = sorted(by_year[year], key=lambda r: -r["score"])
        picks = []
        for row in ranked:
            if len(picks) == per_year:
                break
            if all(abs(to_day(row["wayback_date"]) - to_day(p["wayback_date"])) >= min_gap
                   for p in picks):
                picks.append(row)
        for row in ranked:  # A sparse year can still fill its slots.
            if len(picks) == per_year:
                break
            if row not in picks:
                picks.append(row)
        for rank, row in enumerate(picks, 1):
            chosen.append({**row, "rank": rank,
                           "label": f"{year}_{rank}_{row['wayback_date']}"})
    return chosen


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def add_arguments(ap):
    ap.add_argument("url", help="the page to capture, e.g. http://www.example.com/")
    ap.add_argument("--first-year", type=int, help="earliest crawl year (default: all)")
    ap.add_argument("--last-year", type=int, help="latest crawl year (default: all)")
    ap.add_argument("--title-contains", default="",
                    help="drop captures whose title lacks this text, e.g. error pages")
    ap.add_argument("--per-year", type=int, default=5, help="captures to shortlist per year")
    ap.add_argument("--min-gap-days", type=int, default=30,
                    help="preferred spacing between shortlisted captures in a year")


def run(sw, args):
    outdir = args.outdir
    outdir.mkdir(parents=True, exist_ok=True)

    query = capture_query(args.url, args.first_year, args.last_year)
    docs = sw.search(query)
    if not docs:
        sys.exit(f"No captures found. The query was:\n  {query}")
    kept = [d for d in docs if args.title_contains in d.get("title", "")]
    print(f"{len(docs)} captures, {len(docs) - len(kept)} dropped by title filter",
          file=sys.stderr)

    rows, failed = [], []
    for i, doc in enumerate(kept, 1):
        try:
            rows.append(score_capture(sw, doc))
        except Exception as exc:
            failed.append(doc["wayback_date"])
            print(f"  could not score {doc['wayback_date']}: {exc}", file=sys.stderr)
        if i % 50 == 0:
            print(f"  scored {i}/{len(kept)}", file=sys.stderr)

    write_csv(outdir / "captures_scored.csv", rows, FIELDS)
    picks = shortlist(rows, args.per_year, args.min_gap_days)
    write_csv(outdir / "captures_shortlist.csv", picks, ["label", "rank"] + FIELDS)

    counts = collections.Counter(r["year"] for r in rows)
    chosen = collections.Counter(r["year"] for r in picks)
    for year in sorted(counts):
        print(f"  {year}: {counts[year]} scored, {chosen[year]} shortlisted", file=sys.stderr)
    print(f"{len(rows)} scored, {len(failed)} failed, {len(picks)} shortlisted", file=sys.stderr)
