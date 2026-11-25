"""Screenshot shortlisted captures through SolrWayback playback, Flash via Ruffle.

Every request the browser makes is answered from the archive, so nothing on
the live web can leak into a screenshot. Each capture gets several frames,
because Flash may be blank or mid-animation at any one moment. Results are
recorded in manifest.csv.
"""

import csv
import importlib.resources
import pathlib
import re
import sys
import time
import urllib.parse

from .ruffle import ensure_ruffle

RUFFLE_BOOT = (
    '<script>window.RufflePlayer={config:{autoplay:"on",unmuteOverlay:"hidden",'
    'splashScreen:false,warnOnUnsupportedContent:false,favorFlash:false}};</script>'
    '<script src="/__ruffle__/ruffle.js"></script>'
)
HIDE_TOOLBAR = "#tegModal,#tegContent{display:none !important}"  # SolrWayback's banner
SWF_MAGIC = (b"FWS", b"CWS", b"ZWS")
MIME = {"wasm": "application/wasm", "js": "text/javascript"}
NOT_ARCHIVED = "url has never been harvested"
DROP_HEADERS = {"content-length", "content-encoding", "transfer-encoding"}

HIDE_RUFFLE_ERRORS = """() => {
  let n = 0;
  for (const el of document.querySelectorAll('ruffle-embed,ruffle-object,ruffle-player')) {
    const t = el.shadowRoot ? el.shadowRoot.textContent || '' : '';
    if (/went wrong|failed to load|no longer exists|click to play/i.test(t)) {
      el.style.visibility = 'hidden';
      n++;
    }
  }
  return n;
}"""

MANIFEST_FIELDS = ["label", "year", "rank", "wayback_date", "url", "score", "status",
                   "images", "flash_elements", "swf_loaded", "swf_missing",
                   "flash_errors", "frames_not_archived", "requests_ok",
                   "requests_not_found", "flatness", "seconds", "swf_missing_urls"]


def inject_ruffle(body):
    """Add Ruffle to a page as bytes, leaving the archived encoding untouched.

    Transcoding the page to UTF-8 would garble legacy-encoded text (EUC-KR,
    Shift_JIS, ...) written by external scripts, because those scripts inherit
    the encoding of their page.
    """
    boot = RUFFLE_BOOT.encode("ascii")
    patched, count = re.subn(rb"(<head[^>]*>)", lambda m: m.group(1) + boot, body,
                             count=1, flags=re.I)
    return patched if count else boot + body


def clean_headers(headers, content_type=None):
    kept = {k: v for k, v in headers.items() if k.lower() not in DROP_HEADERS}
    if content_type:
        kept = {k: v for k, v in kept.items() if k.lower() != "content-type"}
        kept["content-type"] = content_type
    return kept


def archive_url(base, date, origin, url):
    """The playback URL that answers a browser request for url."""
    base_parts = urllib.parse.urlsplit(base)
    parts = urllib.parse.urlsplit(url)
    if parts.netloc == base_parts.netloc:
        if parts.path.startswith(base_parts.path + "/"):
            return url  # Already a playback URL.
        # A root-relative link the browser resolved against SolrWayback's host.
        tail = parts.path + (f"?{parts.query}" if parts.query else "")
        return f"{base}/services/web/{date}/{origin}{tail}"
    return f"{base}/services/web/{date}/{url}"


def make_handler(base, date, origin, ruffle_dir, stats):
    """Build the route handler that answers every request from the archive."""

    def handler(route):
        request = route.request
        url = request.url
        if not url.startswith("http"):
            return route.continue_()
        if "/__ruffle__/" in url:
            name = url.split("/__ruffle__/")[-1].split("?")[0]
            path = ruffle_dir / name
            if "/" in name or not path.is_file():
                return route.fulfill(status=404, body="")
            return route.fulfill(status=200, body=path.read_bytes(), headers={
                "content-type": MIME.get(path.suffix[1:], "application/octet-stream")})

        target = archive_url(base, date, origin, url)
        try:
            resp = route.fetch(url=target)
            if resp.status >= 400 and "?" in target and target != url:
                resp = route.fetch(url=target.split("?")[0])
            body = resp.body()
        except Exception:
            stats["requests_not_found"] += 1
            return route.abort()

        missing = resp.status >= 400 or "services/notfound" in resp.url
        stats["requests_not_found" if missing else "requests_ok"] += 1

        content_type = resp.headers.get("content-type", "")
        if request.resource_type == "document" and "html" in content_type.lower():
            return route.fulfill(status=resp.status, body=inject_ruffle(body),
                                 headers=clean_headers(resp.headers))

        if body[:3] in SWF_MAGIC:
            stats["swf_loaded"] += 1
            return route.fulfill(status=200, body=body, headers=clean_headers(
                resp.headers, "application/x-shockwave-flash"))
        if ".swf" in urllib.parse.urlsplit(url).path.lower():
            # A miss is answered with an HTML page, which Ruffle would otherwise
            # draw as a large red error panel across the screenshot.
            stats["swf_missing"] += 1
            stats["swf_missing_urls"].append(url)
            return route.fulfill(status=404, body="")
        return route.fulfill(status=resp.status, body=body,
                             headers=clean_headers(resp.headers))

    return handler


def in_all_frames(page, script):
    results = []
    for frame in page.frames:
        try:
            results.append(frame.evaluate(script))
        except Exception:
            pass
    return results


def flatness(path):
    """Share of the image taken by its most common colour. High suggests a blank shot."""
    from PIL import Image
    with Image.open(path) as im:
        small = im.convert("RGB").resize((160, 120))
    return round(max(small.getcolors(160 * 120))[0] / (160 * 120), 3)


def render(page, sw, row, outdir, ruffle_dir, args):
    date, url = row["wayback_date"], row["url"]
    origin = re.match(r"https?://[^/]+", url).group(0)
    stats = {"requests_ok": 0, "requests_not_found": 0, "swf_loaded": 0,
             "swf_missing": 0, "swf_missing_urls": []}
    page.context.route("**/*", make_handler(sw.base, date, origin, ruffle_dir, stats))

    status = "ok"
    started = time.time()
    try:
        page.goto(sw.playback_url(date, url), wait_until="domcontentloaded",
                  timeout=args.timeout)
    except Exception as exc:
        status = f"navigation:{type(exc).__name__}"
    try:
        page.add_style_tag(content=HIDE_TOOLBAR)
    except Exception:
        pass
    page.wait_for_timeout(args.settle)

    images, flash_errors = [], 0
    for n in range(1, args.frames + 1):
        if n > 1:
            page.wait_for_timeout(args.frame_gap)
        flash_errors = max(flash_errors, sum(in_all_frames(page, HIDE_RUFFLE_ERRORS)))
        out = outdir / f"{row['label']}_f{n}.png"
        page.screenshot(path=str(out), full_page=not args.viewport_only, timeout=args.timeout)
        images.append(out.name)

    flash_elements = sum(in_all_frames(
        page, "document.querySelectorAll('ruffle-embed,ruffle-object,ruffle-player').length"))
    texts = in_all_frames(page, "document.body ? document.body.innerText : ''")
    frames_missing = sum(NOT_ARCHIVED in (t or "").lower() for t in texts)

    return {**row, **stats, "status": status, "images": ";".join(images),
            "flash_elements": flash_elements, "flash_errors": flash_errors,
            "frames_not_archived": frames_missing,
            "flatness": flatness(outdir / images[0]),
            "seconds": round(time.time() - started, 1),
            "swf_missing_urls": " ".join(sorted(set(stats["swf_missing_urls"])))}


def add_arguments(ap):
    ap.add_argument("--captures", type=pathlib.Path,
                    help="CSV of captures to render (default: <outdir>/captures_shortlist.csv)")
    ap.add_argument("--width", type=int, default=1024)
    ap.add_argument("--height", type=int, default=768)
    ap.add_argument("--settle", type=int, default=10000, help="ms to wait before the first frame")
    ap.add_argument("--frames", type=int, default=3, help="screenshots per capture")
    ap.add_argument("--frame-gap", type=int, default=4000, help="ms between screenshots")
    ap.add_argument("--timeout", type=int, default=180000, help="ms per page load")
    ap.add_argument("--viewport-only", action="store_true",
                    help="capture the window only, not the full page height")
    ap.add_argument("--only", help="render only labels containing this text")
    ap.add_argument("--ruffle-dir", help="use this Ruffle build instead of downloading one")


def run(sw, args):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Playwright is missing. Install with: pip install playwright")

    captures = args.captures or args.outdir / "captures_shortlist.csv"
    if not captures.is_file():
        sys.exit(f"No {captures}. Run 'swcap select' first.")
    with open(captures, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if args.only:
        rows = [r for r in rows if args.only in r["label"]]

    ruffle_dir = ensure_ruffle(args.ruffle_dir)
    shim = importlib.resources.files("swcap").joinpath("flash_shim.js").read_text()
    shots = args.outdir / "shots"
    shots.mkdir(parents=True, exist_ok=True)

    manifest = []
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            sys.exit(f"Could not start Chromium ({exc}).\n"
                     "Install it once with: swcap setup")
        for i, row in enumerate(rows, 1):
            ctx = browser.new_context(viewport={"width": args.width, "height": args.height})
            ctx.add_init_script(shim)
            page = ctx.new_page()
            try:
                result = render(page, sw, row, shots, ruffle_dir, args)
            except Exception as exc:
                result = {**row, "status": f"failed:{type(exc).__name__}", "images": ""}
                print(f"  {row['label']} failed: {exc}", file=sys.stderr)
            ctx.close()
            manifest.append(result)
            print(f"  [{i}/{len(rows)}] {row['label']} {result['status']} "
                  f"flash={result.get('flash_elements', '-')} "
                  f"swf={result.get('swf_loaded', '-')}/miss={result.get('swf_missing', '-')} "
                  f"notfound={result.get('requests_not_found', '-')} "
                  f"flat={result.get('flatness', '-')}", file=sys.stderr, flush=True)
        browser.close()

    with open(args.outdir / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(manifest)
    print(f"wrote {args.outdir / 'manifest.csv'} ({len(manifest)} captures)", file=sys.stderr)
