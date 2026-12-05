"""Official M5Stack firmware catalog: fetching, caching and downloads."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import APP_NAME, APP_VERSION

CATALOG_URL = "https://m5burner-api.m5stack.com/api/firmware"
FIRMWARE_URL = "https://m5burner-cdn.m5stack.com/firmware/{file}"
COVER_URL = "https://m5burner-cdn.m5stack.com/cover/{file}"
USER_AGENT = f"{APP_NAME}/{APP_VERSION}"


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def firmware_dir() -> Path:
    p = data_dir() / "firmware"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cover_dir() -> Path:
    p = data_dir() / "covers"
    p.mkdir(parents=True, exist_ok=True)
    return p


def catalog_cache_file() -> Path:
    return data_dir() / "catalog.json"


@dataclass
class FirmwareVersion:
    version: str
    file: str
    published_at: str
    change_log: str

    @property
    def local_path(self) -> Path:
        name = self.file if self.file.lower().endswith(".bin") else self.file + ".bin"
        return firmware_dir() / name

    @property
    def is_downloaded(self) -> bool:
        p = self.local_path
        return p.exists() and p.stat().st_size > 0

    @property
    def url(self) -> str:
        return FIRMWARE_URL.format(file=self.file)


@dataclass
class Firmware:
    fid: str
    name: str
    description: str
    author: str
    category: str
    cover: str
    downloads: int
    github: str
    tags: list[str]
    versions: list[FirmwareVersion]  # newest first

    @property
    def latest(self) -> FirmwareVersion | None:
        return self.versions[0] if self.versions else None

    @property
    def updated(self) -> str:
        return self.latest.published_at if self.latest else ""

    @property
    def cover_url(self) -> str | None:
        return COVER_URL.format(file=self.cover) if self.cover else None

    @property
    def is_official(self) -> bool:
        return self.author.strip().lower() == "m5stack"

    def search_blob(self) -> str:
        return f"{self.name}\n{self.author}\n{self.description}\n{' '.join(self.tags)}".lower()


def _parse(raw: list[dict]) -> list[Firmware]:
    out: list[Firmware] = []
    for item in raw:
        try:
            versions = [
                FirmwareVersion(
                    version=str(v.get("version") or "?"),
                    file=str(v.get("file") or ""),
                    published_at=str(v.get("published_at") or "")[:10],
                    change_log=str(v.get("change_log") or ""),
                )
                for v in (item.get("versions") or [])
                if v.get("file") and v.get("published", True)
                and re.fullmatch(r"[A-Za-z0-9._-]+", str(v.get("file")))
            ]
            if not versions:
                continue
            versions.sort(key=lambda v: v.published_at, reverse=True)
            out.append(Firmware(
                fid=str(item.get("fid") or item.get("_id") or item.get("name")),
                name=str(item.get("name") or "Untitled").strip(),
                description=str(item.get("description") or "").strip(),
                author=str(item.get("author") or "Unknown").strip(),
                category=str(item.get("category") or "third party").strip().lower(),
                cover=str(item.get("cover") or "") if re.fullmatch(r"[A-Za-z0-9._-]*", str(item.get("cover") or "")) else "",
                downloads=int(item.get("download") or 0),
                github=str(item.get("github") or ""),
                tags=[str(t) for t in (item.get("tags") or [])],
                versions=versions,
            ))
        except (TypeError, ValueError):
            continue
    return out


def _open(url: str, timeout: float = 30):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_catalog() -> tuple[list[Firmware], bool]:
    """Fetch the catalog online, falling back to the on-disk cache.

    Returns (firmwares, from_cache).
    """
    cache = catalog_cache_file()
    try:
        with _open(CATALOG_URL) as r:
            raw = json.loads(r.read().decode("utf-8"))
        if not isinstance(raw, list):
            raise ValueError("Unexpected catalog format")
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw), encoding="utf-8")
        tmp.replace(cache)
        return _parse(raw), False
    except Exception:
        if cache.exists():
            raw = json.loads(cache.read_text(encoding="utf-8"))
            return _parse(raw), True
        raise


def cache_age_text() -> str:
    cache = catalog_cache_file()
    if not cache.exists():
        return "never"
    mins = int((time.time() - cache.stat().st_mtime) / 60)
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins} min ago"
    if mins < 60 * 24:
        return f"{mins // 60} h ago"
    return f"{mins // (60 * 24)} days ago"


def download_file(url: str, dest: Path, progress=None, cancelled=lambda: False) -> Path:
    """Download url to dest atomically. progress(done, total) is called periodically."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    with _open(url, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            if cancelled():
                f.close()
                tmp.unlink(missing_ok=True)
                raise InterruptedError("Download cancelled")
            chunk = r.read(64 * 1024)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if total and done != total:
        tmp.unlink(missing_ok=True)
        raise IOError(f"Incomplete download ({done} of {total} bytes)")
    tmp.replace(dest)
    return dest


def cover_path(cover: str) -> Path:
    safe = hashlib.sha1(cover.encode()).hexdigest()[:16] + Path(cover).suffix[:5]
    return cover_dir() / safe


def fetch_cover(cover: str) -> Path | None:
    if not cover:
        return None
    p = cover_path(cover)
    if p.exists() and p.stat().st_size > 0:
        return p
    try:
        download_file(COVER_URL.format(file=cover), p)
        return p
    except Exception:
        return None


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def human_count(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)
