#!/usr/bin/env python3
"""Enrich short IMDb references in data/*.txt using OMDb."""

import csv
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ROOT = Path(__file__).resolve().parent
ID_RE = re.compile(r"(?<![A-Za-z0-9])tt[0-9]{7,}(?![A-Za-z0-9])")
POSTER_HOSTS = {
    "m.media-amazon.com",
    "images-na.ssl-images-amazon.com",
    "ia.media-imdb.com",
}
MAX_LINE_LENGTH = 200
MAX_POSTER_BYTES = 12 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirect())


def download(url, limit):
    request = Request(url, headers={"User-Agent": "movier-enrichment/1.0"})
    with OPENER.open(request, timeout=20) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError("Response too large")
    return body


def candidate(line):
    """Return one IMDb ID only for a short, not-yet-enriched line."""
    if len(line) > MAX_LINE_LENGTH:
        return None
    try:
        columns = next(csv.reader([line], strict=True))
    except (csv.Error, StopIteration):
        columns = []
    if len(columns) > 1:
        return None
    ids = ID_RE.findall(line)
    return ids[0] if len(ids) == 1 else None


def clean(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing movie field")
    return value.replace("\r", " ").replace("\n", " ").strip()


def lookup(movie_id, api_key):
    query = urlencode({"apikey": api_key, "i": movie_id, "r": "json"})
    info = json.loads(download("https://www.omdbapi.com/?" + query, 1024 * 1024))
    if not isinstance(info, dict) or info.get("Response") != "True" or info.get("imdbID") != movie_id:
        raise ValueError("Movie not found")
    fields = [movie_id, clean(info.get("Title")), clean(info.get("Year")), clean(info.get("Actors"))]
    poster = info.get("Poster")
    if not isinstance(poster, str):
        raise ValueError("Missing poster")
    url = urlsplit(poster)
    if (url.scheme != "https" or url.hostname not in POSTER_HOSTS
            or url.username is not None or url.password is not None
            or url.port not in (None, 443)):
        raise ValueError("Invalid poster URL")
    image = download(poster, MAX_POSTER_BYTES)
    if not image.startswith(b"\xff\xd8\xff"):
        raise ValueError("Poster is not a JPEG")
    return fields, image


def atomic_write(path, data):
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            name = temp.name
            temp.write(data)
        os.replace(name, path)
    finally:
        if name is not None and os.path.exists(name):
            os.unlink(name)


def enrich_file(path, image_dir, api_key):
    original = path.read_bytes()
    text = original.decode("utf-8")
    lines = text.split("\n")
    created = []
    changed = False
    for index, line in enumerate(lines):
        ending = "\r" if line.endswith("\r") else ""
        content = line[:-1] if ending else line
        movie_id = candidate(content)
        if not movie_id:
            continue
        poster_path = image_dir / (movie_id + ".jpg")
        if poster_path.exists():
            continue
        try:
            fields, image = lookup(movie_id, api_key)
            atomic_write(poster_path, image)
        except (OSError, ValueError, UnicodeError):
            print(f"Could not enrich {movie_id}; will retry later.", file=sys.stderr)
            continue
        created.append(poster_path)
        output = io.StringIO(newline="")
        csv.writer(output, lineterminator="\n").writerow(fields)
        lines[index] = output.getvalue()[:-1] + ending
        changed = True
    if changed:
        try:
            atomic_write(path, "\n".join(lines).encode("utf-8"))
        except OSError:
            for poster_path in created:
                try:
                    poster_path.unlink()
                except OSError:
                    pass
            raise


def main():
    api_key = os.environ.get("OMDB_API_KEY")
    if not api_key:
        print("OMDB_API_KEY is required.", file=sys.stderr)
        return 1
    image_dir = ROOT / "img"
    image_dir.mkdir(exist_ok=True)
    failed = False
    for path in sorted((ROOT / "data").glob("*.txt")):
        try:
            enrich_file(path, image_dir, api_key)
        except (OSError, UnicodeError):
            print(f"Could not process {path.name}.", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
