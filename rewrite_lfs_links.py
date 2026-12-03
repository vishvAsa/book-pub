#!/usr/bin/env python3
"""Generate/update directory index.html pages with GitHub Release links from books_manifest.json."""

from __future__ import annotations

from collections import defaultdict
import html
import json
from pathlib import Path
import re
import urllib.parse

MANIFEST_FILE = Path("books_manifest.json")
SKIP_DIRS = {".git", ".github", "__pycache__", "build_github"}


def format_size(num_bytes: int) -> str:
  for unit in ("B", "KB", "MB", "GB"):
    if num_bytes < 1024 or unit == "GB":
      return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{num_bytes} B"
    num_bytes /= 1024
  return f"{num_bytes:.1f} GB"


def render_entry_html(filename: str, entry: dict) -> str:
  esc_name = html.escape(filename)
  dl_url = html.escape(entry["download_url"])
  size_str = format_size(int(entry.get("size", 0)))
  if filename.lower().endswith(".pdf"):
    viewer_url = html.escape(
      f"https://docs.google.com/viewer?url={urllib.parse.quote(entry['download_url'], safe='')}"
    )
    return (
      f'<li>{esc_name} ({size_str}): '
      f'[<a href="{viewer_url}">Preview</a>] '
      f'[<a href="{dl_url}">Download</a>]</li>'
    )
  return f'<li>{esc_name} ({size_str}): [<a href="{dl_url}">Download</a>]</li>'


def build_manifest_indices(manifest: dict[str, dict]) -> None:
  dir_files: dict[str, list[tuple[str, dict]]] = defaultdict(list)
  dir_subdirs: dict[str, set[str]] = defaultdict(set)

  for rel_path, entry in sorted(manifest.items()):
    parts = rel_path.split("/")
    parent = "/".join(parts[:-1])
    dir_files[parent].append((parts[-1], entry))
    for i in range(len(parts) - 1):
      anc = "/".join(parts[:i])
      child = parts[i]
      dir_subdirs[anc].add(child)

  all_dirs = set(dir_files.keys()) | set(dir_subdirs.keys())
  for d in sorted(all_dirs):
    dir_path = Path(".") if d == "" else Path(d)
    dir_path.mkdir(parents=True, exist_ok=True)
    index_path = dir_path / "index.html"

    subdirs = sorted(dir_subdirs.get(d, set()))
    files = sorted(dir_files.get(d, []), key=lambda x: x[0])

    # Collect existing non-ebook links from gacts/directory-listing if index.html already exists.
    existing_other_items: list[str] = []
    if index_path.exists():
      raw = index_path.read_text(encoding="utf-8", errors="replace")
      for m in re.finditer(r'<a href="\./([^"]+)">([^<]+)</a>', raw):
        href, text = m.group(1), m.group(2)
        if href.endswith("/") or href == "../":
          continue
        if href == "books_manifest.json" or href.endswith(".py"):
          continue
        if any(href == fn for fn, _ in files):
          continue
        existing_other_items.append(
          f'<li><a href="./{html.escape(href)}">{html.escape(text)}</a></li>'
        )

    title = "/" if d == "" else f"/{d}/"
    items_html: list[str] = []
    if d != "":
      items_html.append('<li><a href="../">../</a></li>')
    for sd in subdirs:
      items_html.append(
        f'<li><a href="./{html.escape(sd)}/">{html.escape(sd)}/</a></li>'
      )
    for fn, entry in files:
      items_html.append(render_entry_html(fn, entry))
    items_html.extend(existing_other_items)

    page = (
      "<!DOCTYPE html>\n"
      "<html>\n<head>\n"
      '  <meta charset="utf-8">\n'
      f"  <title>book-pub {html.escape(title)}</title>\n"
      "  <style>body{font-family:sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;line-height:1.6}li{margin:.25rem 0}</style>\n"
      "</head>\n<body>\n"
      f"  <h1>book-pub: {html.escape(title)}</h1>\n"
      "  <ul>\n"
      + "\n".join(f"    {item}" for item in items_html)
      + "\n  </ul>\n</body>\n</html>\n"
    )
    index_path.write_text(page, encoding="utf-8")


def main() -> None:
  if not MANIFEST_FILE.exists():
    print("No books_manifest.json found; nothing to rewrite.")
    return
  manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
  build_manifest_indices(manifest)
  print(f"Generated release index pages for {len(manifest)} manifest entries.")


if __name__ == "__main__":
  main()
