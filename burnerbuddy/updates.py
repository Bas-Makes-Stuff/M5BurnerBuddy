"""Checks GitHub Releases for a newer version of the app.

Only the public GitHub API is contacted; no information about the user or
their device is sent.
"""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass

from . import APP_NAME, APP_VERSION, GITHUB_REPO

LATEST_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"


@dataclass
class Release:
    version: str        # e.g. "1.2.0"
    name: str
    url: str            # release page
    download_url: str   # direct .exe asset if present, else the release page
    notes: str


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v.split("-")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def is_newer(remote: str, local: str = APP_VERSION) -> bool:
    return parse_version(remote) > parse_version(local)


def fetch_latest(timeout: float = 15) -> Release:
    req = urllib.request.Request(LATEST_URL, headers={
        "User-Agent": f"{APP_NAME}/{APP_VERSION}",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "")
    exe = next((a.get("browser_download_url") for a in data.get("assets") or []
                if str(a.get("name", "")).lower().endswith(".exe")), None)
    page = str(data.get("html_url") or RELEASES_PAGE)
    return Release(
        version=tag.lstrip("vV"),
        name=str(data.get("name") or tag),
        url=page,
        download_url=exe or page,
        notes=str(data.get("body") or ""),
    )


def check() -> Release | None:
    """Return the latest release if it is newer than this build, else None."""
    rel = fetch_latest()
    return rel if rel.version and is_newer(rel.version) else None
