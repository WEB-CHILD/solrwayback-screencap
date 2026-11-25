"""swcap: screenshot archived web pages from a local SolrWayback, Flash included."""

import argparse
import os
import pathlib
import subprocess
import sys

from . import rendering, scoring, sheet
from .archive import DEFAULT_BASE, ENV_VAR, SolrWayback
from .ruffle import ensure_ruffle

STEPS = {
    "select": (scoring, "score every capture of a URL and shortlist the best per year"),
    "render": (rendering, "screenshot the shortlisted captures"),
    "sheet": (sheet, "build the contact sheet for choosing captures"),
}


def common(ap):
    ap.add_argument("--solrwayback", default=os.environ.get(ENV_VAR, DEFAULT_BASE),
                    metavar="URL",
                    help=f"SolrWayback base URL (default: ${ENV_VAR} or {DEFAULT_BASE})")
    ap.add_argument("-o", "--outdir", type=pathlib.Path, default=pathlib.Path("screencap-output"),
                    help="where CSVs, screenshots and the contact sheet go "
                         "(default: ./screencap-output)")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="swcap", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True, metavar="COMMAND")

    run_all = sub.add_parser("run", help="select, render and build the sheet in one go",
                             description="Run select, render and sheet in order.")
    common(run_all)
    for name, (module, summary) in STEPS.items():
        step = sub.add_parser(name, help=summary, description=module.__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
        common(step)
        module.add_arguments(step)
        module.add_arguments(run_all)

    sub.add_parser("setup", help="download Chromium and Ruffle (once, before the first render)")

    args = ap.parse_args(argv)
    if args.command == "setup":
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)
        ensure_ruffle()
        return
    sw = SolrWayback(args.solrwayback)
    if args.command in ("select", "render", "run"):
        sw.check()
    if args.command == "run":
        for module, _ in STEPS.values():
            module.run(sw, args)
        print(f"Open {args.outdir / 'contact_sheet.html'} to choose captures.")
    else:
        STEPS[args.command][0].run(sw, args)


if __name__ == "__main__":
    main()
