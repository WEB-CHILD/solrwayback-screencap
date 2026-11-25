"""Download and cache the Ruffle Flash emulator.

Ruffle (MIT or Apache-2.0, https://ruffle.rs) is not bundled. The pinned
self-hosted build is downloaded once, checked against its SHA-256, and kept in
the user cache directory.
"""

import hashlib
import io
import os
import pathlib
import sys
import urllib.request
import zipfile

VERSION = "0.5.0"
URL = (f"https://github.com/ruffle-rs/ruffle/releases/download/v{VERSION}/"
       f"ruffle-{VERSION}-web-selfhosted.zip")
SHA256 = "4e0d44ba990f9fe3434d7848f740348299bd6c473db59fb5f8606b750fcc5760"


def cache_dir():
    root = os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache"
    return pathlib.Path(root) / "swcap" / f"ruffle-{VERSION}"


def ensure_ruffle(directory=None):
    """Return a directory holding ruffle.js, downloading Ruffle if needed."""
    if directory:
        directory = pathlib.Path(directory)
        if not (directory / "ruffle.js").is_file():
            sys.exit(f"No ruffle.js in {directory}")
        return directory

    directory = cache_dir()
    if (directory / "ruffle.js").is_file():
        return directory

    print(f"Downloading Ruffle {VERSION} (about 15 MB, once) ...", file=sys.stderr)
    with urllib.request.urlopen(URL, timeout=300) as resp:
        data = resp.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        sys.exit(f"Ruffle download has the wrong checksum ({digest}), not using it.")
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.extractall(directory)
    print(f"Ruffle installed in {directory}", file=sys.stderr)
    return directory
