"""
DramaBox Downloader — backend
Used by the GUI (ui.py). Run:  python main.py
"""

import http.cookiejar
import io
import json
import os
import re
import sys

# Force UTF-8 output so Chinese/Korean/Japanese episode names print correctly
# on Windows terminals that default to cp1252 or similar.
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.dramaboxdb.com/",
    "Accept-Language": "en-US,en;q=0.9",
}

CHUNK_SIZE = 64 * 1024  # 64 KB download chunks

# Default cookies.txt location (project root, two levels above this file)
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_COOKIE_FILE = os.path.join(_PROJECT_ROOT, "cookies.txt")

# Global session — cookies are attached here once loaded
SESSION = requests.Session()
SESSION.headers.update(HEADERS)


# ---------------------------------------------------------------------------
# Cookie loading
# ---------------------------------------------------------------------------

def load_cookies(cookie_file: str) -> bool:
    """
    Load a Netscape-format cookies.txt file into the global SESSION.
    Returns True if loaded successfully, False otherwise.
    """
    if not os.path.exists(cookie_file):
        return False

    jar = http.cookiejar.MozillaCookieJar(cookie_file)
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
        SESSION.cookies.update(jar)
        return True
    except Exception as exc:
        print(f"  Warning: could not load cookies from {cookie_file}: {exc}")
        return False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def sanitize(name: str) -> str:
    """Strip characters that are invalid in Windows filenames."""
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()


def get_next_data(url: str) -> dict:
    """Fetch a page (with session cookies) and extract the __NEXT_DATA__ JSON."""
    resp = SESSION.get(url, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    tag = soup.find("script", id="__NEXT_DATA__")
    if not tag or not tag.string:
        raise ValueError(
            "Could not find __NEXT_DATA__ on the page.\n"
            "The site may have changed its structure."
        )
    return json.loads(tag.string)


def flatten_chapter_list(chapter_list) -> list:
    """
    chapterList can be either:
      - a flat list of episode dicts, or
      - a dict like {"1-50": [...], "51-100": [...]}
    Returns a single flat list in episode order.
    """
    if isinstance(chapter_list, list):
        return chapter_list
    if isinstance(chapter_list, dict):
        episodes = []
        for val in chapter_list.values():
            if isinstance(val, list):
                episodes.extend(val)
        return episodes
    return []


def parse_range(text: str):
    """
    Parse a user episode range string into (start, end) tuple.
    '3'    -> (3, 3)
    '1-10' -> (1, 10)
    Returns None if text is empty.
    """
    text = text.strip()
    if not text:
        return None
    if "-" in text:
        parts = text.split("-", 1)
        return int(parts[0]), int(parts[1])
    n = int(text)
    return n, n


# ---------------------------------------------------------------------------
# Download logic
# ---------------------------------------------------------------------------

def download_mp4(mp4_url: str, filepath: str, label: str) -> None:
    """Stream-download an MP4 file with a progress bar."""
    resp = SESSION.get(mp4_url, stream=True, timeout=60)
    resp.raise_for_status()
    total = int(resp.headers.get("content-length", 0))

    with open(filepath, "wb") as f, tqdm(
        desc=f"  {label}",
        total=total,
        unit="B",
        unit_scale=True,
        unit_divisor=1024,
        ncols=80,
    ) as bar:
        for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
            if chunk:
                f.write(chunk)
                bar.update(len(chunk))


def download_episode_object(ep: dict, index: int, folder: str) -> None:
    """Download one episode dict to the given folder."""
    ep_name = ep.get("name") or f"Episode {index}"
    mp4_url = ep.get("mp4", "").strip()

    if not mp4_url:
        # Locked episode — no URL available even after auth
        print(f"  [Ep {index:02d}] {ep_name} — locked (not purchased on your account), skipping.")
        return

    filename = f"Ep{index:02d}_{sanitize(ep_name)}.mp4"
    filepath = os.path.join(folder, filename)

    if os.path.exists(filepath):
        print(f"  [Ep {index:02d}] {ep_name} — already downloaded, skipping.")
        return

    print(f"\n  Downloading Ep {index:02d}: {ep_name}")
    try:
        download_mp4(mp4_url, filepath, ep_name)
        print(f"  Saved → {filepath}")
    except Exception as exc:
        if os.path.exists(filepath):
            os.remove(filepath)
        print(f"  ERROR downloading Ep {index:02d}: {exc}")


# ---------------------------------------------------------------------------
# Series download (from /movie/ page)
# ---------------------------------------------------------------------------

def download_series(url: str, output_dir: str, ep_range=None, include_locked: bool = False) -> None:
    print(f"\nFetching series info…")
    data = get_next_data(url)
    props = data.get("props", {}).get("pageProps", {})

    # Get drama title
    book_info = props.get("bookInfo", props.get("detail", {}))
    drama_name = (
        book_info.get("bookNameEn")
        or book_info.get("bookName")
        or re.search(r"/movie/\d+/([^/?#]+)", url).group(1).replace("-", " ").title()
    )

    chapter_list = flatten_chapter_list(props.get("chapterList", []))
    if not chapter_list:
        print("\nNo episode data found in the page.")
        print("Tip: the URL may not be a series page, or you may need to log in.")
        return

    unlocked = [ep for ep in chapter_list if ep.get("unlock")]
    locked   = [ep for ep in chapter_list if not ep.get("unlock")]

    print(f"\nDrama    : {drama_name}")
    print(f"Episodes : {len(chapter_list)} total")
    print(f"  Unlocked (have video URL) : {len(unlocked)}")
    print(f"  Locked   (no video URL)   : {len(locked)}")

    # When include_locked=True we try all episodes — those without a video URL
    # will be skipped gracefully inside download_episode_object.
    candidates = chapter_list if include_locked else unlocked

    if not candidates:
        print("\nNo downloadable episodes found.")
        if locked and not include_locked:
            print("Tip: If you have a paid account, export cookies.txt and re-run.")
        return

    # Apply episode range filter (1-based index over all candidates)
    to_download = candidates
    if ep_range:
        start, end = ep_range
        to_download = [ep for i, ep in enumerate(candidates, 1) if start <= i <= end]
        print(f"\nRange    : episodes {start}–{end} → {len(to_download)} in range")

    if not to_download:
        print("\nNo episodes match the requested range.")
        return

    folder = os.path.join(output_dir, sanitize(drama_name))
    os.makedirs(folder, exist_ok=True)
    print(f"Saving to: {folder}\n")

    for i, ep in enumerate(to_download, 1):
        download_episode_object(ep, i, folder)

    print("\n✓ Done!")


# ---------------------------------------------------------------------------
# Single episode download (from /ep/ page)
# ---------------------------------------------------------------------------

def download_single_episode(url: str, output_dir: str) -> None:
    print(f"\nFetching episode info…")
    data = get_next_data(url)
    props = data.get("props", {}).get("pageProps", {})

    chapter = props.get("chapterInfo") or props.get("chapter") or {}

    # Fallback: locate in chapterList by chapterId from URL
    if not chapter:
        match = re.search(r"/ep/\d+[^/]*/(\d+)_", url)
        if match:
            cid = match.group(1)
            for ep in flatten_chapter_list(props.get("chapterList", [])):
                if str(ep.get("chapterId")) == cid:
                    chapter = ep
                    break

    if not chapter:
        print("Could not find episode info in the page data.")
        return

    if not chapter.get("unlock") or not chapter.get("mp4", "").strip():
        print("This episode is locked — it has no video URL.")
        print("If you own it, make sure your cookies.txt is loaded and try again.")
        return

    book_name = chapter.get("bookNameEn") or chapter.get("bookName") or "Drama"
    ep_name   = chapter.get("name") or "Episode"
    mp4_url   = chapter.get("mp4", "").strip()

    folder   = os.path.join(output_dir, sanitize(book_name))
    os.makedirs(folder, exist_ok=True)
    filename = f"{sanitize(ep_name)}.mp4"
    filepath = os.path.join(folder, filename)

    print(f"\nDrama  : {book_name}")
    print(f"Episode: {ep_name}")
    print(f"Saving : {filepath}\n")

    if os.path.exists(filepath):
        print("File already exists — skipping.")
        return

    try:
        download_mp4(mp4_url, filepath, ep_name)
        print(f"\n✓ Saved → {filepath}")
    except Exception as exc:
        if os.path.exists(filepath):
            os.remove(filepath)
        print(f"\nERROR: {exc}")

