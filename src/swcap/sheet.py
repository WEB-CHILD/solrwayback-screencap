"""Build the contact sheet: every rendered capture, grouped by year.

Open contact_sheet.html in a browser, tick the captures to keep (any number per
year), and use the download button to save them as chosen_captures.csv.
"""

import collections
import csv
import html
import json
import sys
import urllib.parse

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root { --bg:#f6f6f3; --card:#fff; --ink:#1d1d1b; --muted:#66665f; --line:#d9d9d2;
        --accent:#17613f; --warn:#a33a12; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#161615; --card:#222220; --ink:#ecece6; --muted:#a3a39a; --line:#3a3a36;
          --accent:#3c9a6c; --warn:#e0805a; }
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
       font:15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
a { color:var(--accent); }
header { position:sticky; top:0; z-index:2; background:var(--card);
         border-bottom:1px solid var(--line); padding:12px 20px;
         display:flex; gap:16px; align-items:center; flex-wrap:wrap; }
h1 { font-size:18px; margin:0; overflow-wrap:anywhere; }
#progress { color:var(--muted); }
button { margin-left:auto; font:inherit; padding:7px 14px; border-radius:6px; cursor:pointer;
         border:1px solid var(--accent); background:var(--accent); color:#fff; }
button:disabled { background:transparent; color:var(--muted); border-color:var(--line); cursor:default; }
section { padding:18px 20px 6px; }
h2 { font-size:17px; margin:0 0 10px; }
.grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(290px, 1fr)); gap:14px; }
.card { background:var(--card); border:2px solid var(--line); border-radius:8px; padding:10px; }
.card.picked { border-color:var(--accent); }
.frames { display:grid; grid-template-columns:repeat(3, 1fr); gap:4px; }
.frames img { width:100%; height:190px; object-fit:cover; object-position:top;
              border:1px solid var(--line); display:block; }
.pick { display:flex; gap:8px; align-items:center; font-weight:600; margin:9px 0 4px; cursor:pointer; }
.facts { color:var(--muted); font-size:13px; margin:0; }
.warn { color:var(--warn); font-size:13px; margin:4px 0 0; }
</style></head><body>
<header><h1>__TITLE__</h1><span id="progress"></span>
<button id="save" disabled>Download chosen_captures.csv</button></header>
__SECTIONS__
<script>
const CAPTURES = __DATA__;
const YEARS = [...new Set(CAPTURES.map(c => c.year))];
const KEY = __KEY__;
let picks = {};
try { picks = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) {}

function refresh() {
  document.querySelectorAll(".card").forEach(card => {
    const input = card.querySelector("input");
    input.checked = !!picks[input.value];
    card.classList.toggle("picked", input.checked);
  });
  const chosen = CAPTURES.filter(c => picks[c.label]);
  const years = new Set(chosen.map(c => c.year)).size;
  document.getElementById("progress").textContent =
    chosen.length + " captures chosen, covering " + years + " of " + YEARS.length + " years";
  document.getElementById("save").disabled = chosen.length === 0;
  try { localStorage.setItem(KEY, JSON.stringify(picks)); } catch (e) {}
}
document.addEventListener("change", e => {
  if (e.target.matches("input[type=checkbox]")) {
    if (e.target.checked) picks[e.target.value] = true; else delete picks[e.target.value];
    refresh();
  }
});
document.getElementById("save").addEventListener("click", () => {
  const cols = ["year", "label", "wayback_date", "url", "playback"];
  const quote = v => '"' + String(v).replace(/"/g, '""') + '"';
  const rows = CAPTURES.filter(c => picks[c.label]);
  const text = [cols.join(",")].concat(rows.map(r => cols.map(c => quote(r[c])).join(","))).join("\\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text + "\\n"], {type: "text/csv"}));
  a.download = "chosen_captures.csv";
  a.click();
});
refresh();
</script></body></html>
"""


def card(row, playback):
    esc = html.escape
    date = row["wayback_date"]
    day = f"{date[:4]}-{date[4:6]}-{date[6:8]}"
    images = [i for i in row["images"].split(";") if i]
    frames = "".join(
        f'<a href="shots/{esc(urllib.parse.quote(i))}" target="_blank">'
        f'<img loading="lazy" src="shots/{esc(urllib.parse.quote(i))}" '
        f'alt="Capture from {day}, frame {n}"></a>' for n, i in enumerate(images, 1))
    warnings = []
    if row["status"] != "ok":
        warnings.append(f"Render problem: {row['status']}")
    if int(row.get("swf_missing") or 0):
        warnings.append(f"{row['swf_missing']} Flash file(s) not archived")
    if int(row.get("flash_errors") or 0):
        warnings.append(f"{row['flash_errors']} Flash element(s) failed to play")
    if int(row.get("frames_not_archived") or 0):
        warnings.append(f"{row['frames_not_archived']} frame(s) not archived")
    if float(row.get("flatness") or 0) > 0.85:
        warnings.append("Mostly one colour, may be blank")
    notes = "".join(f'<p class="warn">{esc(w)}</p>' for w in warnings)
    return (
        f'<div class="card"><div class="frames">{frames}</div>'
        f'<label class="pick"><input type="checkbox" name="pick" '
        f'value="{esc(row["label"])}">{day}</label>'
        f'<p class="facts">Flash files loaded: {esc(row.get("swf_loaded") or "0")} · '
        f'Requests missing: {esc(row.get("requests_not_found") or "0")} · '
        f'Score: {esc(row.get("score") or "")} · '
        f'<a href="{esc(playback)}" target="_blank">Open playback</a></p>'
        f'{notes}</div>')


def add_arguments(ap):
    ap.add_argument("--title", help="page heading (default: the captured URL)")


def run(sw, args):
    manifest = args.outdir / "manifest.csv"
    if not manifest.is_file():
        sys.exit(f"No {manifest}. Run 'swcap render' first.")
    with open(manifest, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        sys.exit(f"{manifest} is empty.")

    shown_url = rows[0]["url"].replace(":80/", "/", 1)
    title = args.title or f"{shown_url} capture QA"
    by_year = collections.defaultdict(list)
    for row in rows:
        row["playback"] = sw.playback_url(row["wayback_date"], row["url"])
        by_year[row["year"]].append(row)
    sections = "".join(
        f'<section><h2>{year}</h2><div class="grid">'
        + "".join(card(r, r["playback"]) for r in by_year[year]) + "</div></section>"
        for year in sorted(by_year))
    data = json.dumps([{k: r[k] for k in ("year", "label", "wayback_date", "url", "playback")}
                       for r in rows])
    key = json.dumps(f"swcap-picks:{rows[0]['url']}")

    def script_safe(text):
        return text.replace("</", "<\\/")

    page = (PAGE.replace("__TITLE__", html.escape(title))
                .replace("__KEY__", script_safe(key))
                .replace("__SECTIONS__", sections)
                .replace("__DATA__", script_safe(data)))
    out = args.outdir / "contact_sheet.html"
    out.write_text(page, encoding="utf-8")
    print(f"wrote {out} ({len(rows)} captures)", file=sys.stderr)
