# solrwayback-screencap

Screenshots of archived web pages over time, taken from a local
[SolrWayback](https://github.com/netarchivesuite/solrwayback), with Flash played
by [Ruffle](https://ruffle.rs).

Give it a URL. It finds every archived capture of that page, scores how complete
each one is, screenshots the best few per year, and builds a contact sheet where
you tick the captures to keep.


## Requirements

- Python 3.9 or newer
- A running SolrWayback (4.x or newer), with your WARC/ARC files indexed

## Install

```sh
pipx install git+https://github.com/WEB-CHILD/solrwayback-screencap
swcap setup
```

Or from a checkout:

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/swcap setup
```

`swcap setup` downloads, once, the Chromium build Playwright uses and Ruffle
0.5.0 (about 15 MB). Ruffle is checked against a pinned SHA-256 and cached in
`~/.cache/swcap/`. Without internet access, unzip a Ruffle self-hosted build
somewhere and pass `--ruffle-dir` to `swcap render`.

## Pointing it at your SolrWayback

The default is `http://localhost:8080/solrwayback`. If yours runs on another
port or host, either pass the base URL each time:

```sh
swcap run http://www.example.com/ --solrwayback http://localhost:8090/solrwayback
```

or set it once in your shell:

```sh
export SOLRWAYBACK_URL=http://archive.example.org:8090/solrwayback
```

If you leave off the `/solrwayback` path, swcap tries adding it.

## Usage

All in one go:

```sh
swcap run http://www.example.com/ --first-year 1999 --last-year 2005
open screencap-output/contact_sheet.html
```

Or step by step, which lets you re-render without rescoring:

```sh
swcap select http://www.example.com/ --first-year 1999 --last-year 2005
swcap render
swcap sheet
```

Use `-o DIR` to keep several pages apart, for example `-o shots/example-front`.
Use `swcap COMMAND --help` for every option.

Tick the captures to keep on the contact sheet (any number per year) and
download `chosen_captures.csv`. Ticks are remembered by the browser.

### Useful options

| Option | Step | What it does |
|---|---|---|
| `--title-contains TEXT` | select | Drop captures whose title lacks TEXT. Good for skipping error and redirect pages. |
| `--per-year N` | select | Captures to shortlist per year (default 5). |
| `--min-gap-days N` | select | Preferred spacing between a year's picks (default 30). |
| `--frames N`, `--frame-gap MS` | render | Screenshots per capture and the time between them (default 3, 4000 ms). |
| `--settle MS` | render | Wait before the first screenshot (default 10000). |
| `--width`, `--height` | render | Browser window size (default 1024x768). |
| `--viewport-only` | render | Capture the window only, not the full page height. |
| `--only TEXT` | render | Re-render only captures whose label contains TEXT, e.g. `2003`. |

## How captures are scored

```
score = 0.5 x share of the page's resources found in the archive
      + 0.3 x share of resources crawled within 30 days of the page
      + 0.2 x share of referenced Flash files found
```

If a page names no Flash files, the Flash part is left out:

```
score = 0.625 x share of the page's resources found in the archive
      + 0.375 x share of resources crawled within 30 days of the page
```

The numbers come from SolrWayback's `timestampsforpage` service. The score only
decides what gets rendered. Choose the final captures by looking at them: Flash
inside frames, for example, is invisible to the score.

A rendered page is assembled from the closest capture of each resource, which
may be from a different date than the page itself. `median_gap_days` and
`max_gap_days` in `captures_scored.csv` show how far apart they are. Check the
playback link on the contact sheet when the date matters.

## Output

| File | Contents |
|---|---|
| `captures_scored.csv` | Every capture and its score. |
| `captures_shortlist.csv` | The captures chosen for rendering. You can edit this by hand before `swcap render`. |
| `shots/` | PNG screenshots, several frames per capture. |
| `manifest.csv` | Render results: Flash files loaded and missing, requests not found, and how blank each shot looks. |
| `contact_sheet.html` | The page for choosing captures. |

## How matching works

The URL you give is normalised the way SolrWayback's `url_norm` field stores
URLs: lowercase, `http`, no `www.`, no default port. Only HTTP 200 HTML captures
are used. If nothing is found, swcap prints the Solr query it ran, so you can
try it in the SolrWayback search box.

## Limitations

- Only SolrWayback is supported, because scoring and playback both use its API.
- Ruffle covers most, not all, of Flash. Shockwave (Director) and Java applets
  are not rendered.
- Pages that build their URLs in JavaScript may request things the archive never
  saw. Those show up as `requests_not_found` in `manifest.csv`.

## Licence

MIT, see [LICENSE](LICENSE). Ruffle, which is downloaded by `swcap setup` and
not included here, is available under MIT or Apache-2.0.

## Development

```sh
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```
