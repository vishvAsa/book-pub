#!/usr/bin/env python3
"""Generate a collapsible vishvAsa-themed tree at /index.html and per-directory index.html pages from books_manifest.json."""

from __future__ import annotations

from collections import defaultdict
import html
import json
from pathlib import Path
import re
import urllib.parse

MANIFEST_FILE = Path("books_manifest.json")
MAIN_SITE_URL = "https://vishvasa.github.io/"
BOOK_PUB_BASE_URL = "https://vishvasa.github.io/book-pub/"

COMMON_CSS = """
  :root {
    --vishvasa-gold: #ffd700;
    --vishvasa-light-yellow: #fbf1a9;
    --vishvasa-wheat: #f5deb3;
    --vishvasa-near-white: #f4f4f4;
    --vishvasa-light-gray: #eeeeee;
    --vishvasa-accent: #2a82a5;
    --vishvasa-link: #0056b3;
    --vishvasa-border: #d8d8d8;
    --vishvasa-text: #212529;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans Devanagari", sans-serif;
    background-color: var(--vishvasa-near-white);
    color: var(--vishvasa-text);
    line-height: 1.55;
  }
  header.site-header {
    background-color: var(--vishvasa-gold);
    border-bottom: 1px solid #d4b200;
    padding: 0.75rem 1.25rem;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
  }
  .brand-group {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.75rem;
  }
  .home-btn {
    display: inline-block;
    padding: 0.4rem 0.75rem;
    background-color: var(--vishvasa-light-yellow);
    border: 1px solid #b89b00;
    border-radius: 4px;
    color: var(--vishvasa-text);
    text-decoration: none;
    font-weight: 600;
  }
  .home-btn:hover {
    background-color: var(--vishvasa-wheat);
    text-decoration: none;
  }
  .site-title {
    margin: 0;
    font-size: 1.25rem;
    font-weight: 700;
  }
  .site-subtitle {
    font-size: 0.9rem;
    color: #4a3f00;
  }
  main {
    max-width: 1100px;
    margin: 1.25rem auto;
    padding: 1rem 1.25rem;
    background: #ffffff;
    border: 1px solid var(--vishvasa-border);
    border-radius: 6px;
  }
  .controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 1rem;
    padding-bottom: 0.75rem;
    border-bottom: 1px solid var(--vishvasa-border);
  }
  .controls input[type="search"] {
    flex: 1 1 260px;
    padding: 0.45rem 0.7rem;
    border: 1px solid #bbb;
    border-radius: 4px;
    font-size: 0.95rem;
  }
  .controls button {
    padding: 0.42rem 0.75rem;
    border: 1px solid #bbb;
    border-radius: 4px;
    background: var(--vishvasa-light-gray);
    color: var(--vishvasa-text);
    cursor: pointer;
    font-size: 0.9rem;
  }
  .controls button:hover {
    background: var(--vishvasa-wheat);
  }
  .stats {
    font-size: 0.88rem;
    color: #555;
    margin-left: auto;
  }
  details.dir-node {
    margin: 0.35rem 0;
    border-left: 2px solid var(--vishvasa-wheat);
    padding-left: 0.65rem;
  }
  details.dir-node > summary {
    cursor: pointer;
    padding: 0.28rem 0.55rem;
    background-color: var(--vishvasa-light-gray);
    border-radius: 4px;
    font-weight: 600;
    list-style-position: inside;
  }
  details.dir-node > summary:hover {
    background-color: var(--vishvasa-wheat);
  }
  details.dir-node[open] > summary {
    background-color: var(--vishvasa-light-yellow);
  }
  .dir-meta {
    font-weight: 400;
    font-size: 0.85rem;
    color: #555;
    margin-left: 0.4rem;
  }
  .dir-link {
    font-weight: 400;
    font-size: 0.82rem;
    margin-left: 0.45rem;
    color: var(--vishvasa-accent);
    text-decoration: none;
  }
  .dir-link:hover { text-decoration: underline; }
  ul.file-list {
    list-style: none;
    margin: 0.35rem 0 0.4rem 0.4rem;
    padding: 0;
  }
  li.file-item {
    padding: 0.22rem 0.45rem;
    border-radius: 3px;
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.4rem;
  }
  li.file-item:hover {
    background-color: #fff8dc;
  }
  .ext-badge {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 700;
    padding: 0.05rem 0.35rem;
    border-radius: 3px;
    background: var(--vishvasa-light-gray);
    color: #333;
    border: 1px solid #ccc;
    text-transform: uppercase;
  }
  .ext-pdf { background: #fde8e8; border-color: #f5b7b1; color: #922b21; }
  .ext-epub, .ext-kepub { background: #e8f6f3; border-color: #a3e4d7; color: #0e6251; }
  .ext-azw3, .ext-mobi { background: #ebf5fb; border-color: #aed6f1; color: #1b4f72; }
  .file-size {
    font-size: 0.84rem;
    color: #555;
  }
  a { color: var(--vishvasa-link); text-decoration: none; }
  a:hover { text-decoration: underline; }
  .hidden { display: none !important; }
"""


def format_size(num_bytes: int) -> str:
  val = float(num_bytes)
  for unit in ("B", "KB", "MB", "GB"):
    if val < 1024 or unit == "GB":
      return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
    val /= 1024
  return f"{val:.1f} GB"


def ext_badge_html(filename: str) -> str:
  lower = filename.lower()
  if lower.endswith(".kepub.epub"):
    label, cls = "KEPUB", "ext-kepub"
  elif lower.endswith(".original_epub"):
    label, cls = "ORIG-EPUB", "ext-epub"
  else:
    ext = lower.rsplit(".", 1)[-1] if "." in lower else "FILE"
    label = ext.upper()
    cls = f"ext-{ext}" if ext in {"pdf", "epub", "azw3", "mobi"} else ""
  return f'<span class="ext-badge {cls}">{html.escape(label)}</span>'


def render_entry_html(filename: str, entry: dict, rel_path: str = "") -> str:
  esc_name = html.escape(filename)
  dl_url = html.escape(entry["download_url"])
  size_str = format_size(int(entry.get("size", 0)))
  badge = ext_badge_html(filename)
  search_attr = html.escape((rel_path or filename).lower())
  if filename.lower().endswith(".pdf"):
    viewer_url = html.escape(
      f"https://docs.google.com/viewer?url={urllib.parse.quote(entry['download_url'], safe='')}"
    )
    actions = f'[<a href="{viewer_url}">Preview</a>] [<a href="{dl_url}">Download</a>]'
  else:
    actions = f'[<a href="{dl_url}">Download</a>]'
  return (
    f'<li class="file-item" data-search="{search_attr}">'
    f'{badge} <span class="file-name">{esc_name}</span> '
    f'<span class="file-size">({size_str})</span> '
    f'<span class="file-actions">{actions}</span>'
    f'</li>'
  )


def render_header(subtitle: str, extra_nav: str = "") -> str:
  return (
    '<header class="site-header">\n'
    '  <div class="brand-group">\n'
    f'    <a class="home-btn" href="{MAIN_SITE_URL}">&#x1F6D5; विश्वास-जालक्षेत्रम् (vishvAsa.github.io)</a>\n'
    '    <div>\n'
    '      <div class="site-title">vishvAsa / book-pub</div>\n'
    f'      <div class="site-subtitle">{html.escape(subtitle)}</div>\n'
    '    </div>\n'
    '  </div>\n'
    f'  {extra_nav}\n'
    '</header>'
  )


def build_tree_data(manifest: dict[str, dict]) -> dict:
  root: dict = {"subdirs": {}, "files": [], "count": 0, "size": 0}
  for rel_path, entry in sorted(manifest.items()):
    parts = rel_path.split("/")
    node = root
    size = int(entry.get("size", 0))
    node["count"] += 1
    node["size"] += size
    for part in parts[:-1]:
      if part not in node["subdirs"]:
        node["subdirs"][part] = {"subdirs": {}, "files": [], "count": 0, "size": 0}
      node = node["subdirs"][part]
      node["count"] += 1
      node["size"] += size
    node["files"].append((parts[-1], rel_path, entry))
  return root


def render_tree_node(node: dict, prefix: str = "", depth: int = 0) -> str:
  chunks: list[str] = []
  for dir_name in sorted(node["subdirs"]):
    child = node["subdirs"][dir_name]
    cur_path = f"{prefix}/{dir_name}" if prefix else dir_name
    open_attr = " open" if depth == 0 and len(node["subdirs"]) <= 2 else ""
    dir_href = html.escape(f"./{cur_path}/")
    chunks.append(
      f'<details class="dir-node" data-dir="{html.escape(cur_path.lower())}"{open_attr}>\n'
      f'  <summary>{html.escape(dir_name)}/ '
      f'<span class="dir-meta">({child["count"]} items, {format_size(child["size"])})</span> '
      f'<a class="dir-link" href="{dir_href}" onclick="event.stopPropagation()">[folder]</a></summary>\n'
      f'{render_tree_node(child, cur_path, depth + 1)}\n'
      f'</details>'
    )
  if node["files"]:
    items = "\n".join(
      f"  {render_entry_html(fn, entry, rel_path)}"
      for fn, rel_path, entry in sorted(node["files"], key=lambda x: x[0])
    )
    chunks.append(f'<ul class="file-list">\n{items}\n</ul>')
  return "\n".join(chunks)


def write_root_tree_index(manifest: dict[str, dict]) -> None:
  tree = build_tree_data(manifest)
  tree_html = render_tree_node(tree)
  total_count = tree["count"]
  total_size = format_size(tree["size"])
  page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>vishvAsa / book-pub — Published Ebooks &amp; PDFs</title>
  <style>{COMMON_CSS}</style>
</head>
<body>
  {render_header("Published Ebooks & PDFs (GitHub Releases)")}
  <main>
    <div class="controls">
      <input id="treeFilter" type="search" placeholder="Filter books, authors, formats (e.g. shrI-bhAShyam, _a5.pdf, epub)..." aria-label="Filter artifacts">
      <button type="button" id="expandAllBtn">Expand all</button>
      <button type="button" id="collapseAllBtn">Collapse all</button>
      <span class="stats" id="filterStats">{total_count} artifacts ({total_size})</span>
    </div>
    <div id="artifactTree">
      {tree_html}
    </div>
  </main>
  <script>
    (function () {{
      const tree = document.getElementById("artifactTree");
      const filterInput = document.getElementById("treeFilter");
      const statsEl = document.getElementById("filterStats");
      const allDetails = Array.from(tree.querySelectorAll("details.dir-node"));
      const allItems = Array.from(tree.querySelectorAll("li.file-item"));
      const totalCount = allItems.length;

      document.getElementById("expandAllBtn").addEventListener("click", function () {{
        allDetails.forEach(function (d) {{ d.open = true; }});
      }});
      document.getElementById("collapseAllBtn").addEventListener("click", function () {{
        allDetails.forEach(function (d) {{ d.open = false; }});
      }});

      filterInput.addEventListener("input", function () {{
        const q = filterInput.value.trim().toLowerCase();
        if (!q) {{
          allItems.forEach(function (li) {{ li.classList.remove("hidden"); }});
          allDetails.forEach(function (d) {{
            d.classList.remove("hidden");
            d.open = false;
          }});
          statsEl.textContent = totalCount + " artifacts ({total_size})";
          return;
        }}
        const terms = q.split(/\\s+/).filter(Boolean);
        let visible = 0;
        allItems.forEach(function (li) {{
          const hay = li.getAttribute("data-search") || "";
          const match = terms.every(function (t) {{ return hay.includes(t); }});
          li.classList.toggle("hidden", !match);
          if (match) visible += 1;
        }});
        // Bottom-up visibility for nested directories
        for (let i = allDetails.length - 1; i >= 0; i--) {{
          const d = allDetails[i];
          const hasMatch = d.querySelector("li.file-item:not(.hidden)") !== null;
          d.classList.toggle("hidden", !hasMatch);
          if (hasMatch) d.open = true;
        }}
        statsEl.textContent = visible + " / " + totalCount + " matching artifacts";
      }});
    }})();
  </script>
</body>
</html>
"""
  Path("index.html").write_text(page, encoding="utf-8")


def write_sitemap_and_robots(dirs: list[str]) -> None:
  urls = [BOOK_PUB_BASE_URL] + [
    f"{BOOK_PUB_BASE_URL}{urllib.parse.quote(d, safe='/')}/" for d in dirs if d
  ]
  lines = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
  ]
  for url in urls:
    lines.append(f"  <url><loc>{html.escape(url)}</loc></url>")
  lines.append("</urlset>\n")
  Path("sitemap.xml").write_text("\n".join(lines), encoding="utf-8")
  Path("robots.txt").write_text(
    f"User-agent: *\nAllow: /\nSitemap: {BOOK_PUB_BASE_URL}sitemap.xml\n",
    encoding="utf-8",
  )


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

  # Root gets the full collapsible artifact tree.
  write_root_tree_index(manifest)

  # Subdirectories keep clean per-folder index.html pages so direct folder URLs keep working.
  all_dirs = (set(dir_files.keys()) | set(dir_subdirs.keys())) - {""}
  write_sitemap_and_robots(sorted(all_dirs))
  for d in sorted(all_dirs):
    dir_path = Path(d)
    dir_path.mkdir(parents=True, exist_ok=True)
    index_path = dir_path / "index.html"

    subdirs = sorted(dir_subdirs.get(d, set()))
    files = sorted(dir_files.get(d, []), key=lambda x: x[0])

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
          f'<li class="file-item"><a href="./{html.escape(href)}">{html.escape(text)}</a></li>'
        )

    title = f"/{d}/"
    items_html: list[str] = ['<li class="file-item"><a href="../">../ (parent folder)</a></li>']
    for sd in subdirs:
      items_html.append(
        f'<li class="file-item"><strong><a href="./{html.escape(sd)}/">{html.escape(sd)}/</a></strong></li>'
      )
    for fn, entry in files:
      items_html.append(render_entry_html(fn, entry, f"{d}/{fn}"))
    items_html.extend(existing_other_items)

    depth_up = "../" * len(d.split("/"))
    extra_nav = f'<a class="home-btn" href="{depth_up}index.html">All books (collapsible tree)</a>'
    page = (
      "<!DOCTYPE html>\n"
      '<html lang="en">\n<head>\n'
      '  <meta charset="utf-8">\n'
      '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
      f"  <title>book-pub {html.escape(title)}</title>\n"
      f"  <style>{COMMON_CSS}</style>\n"
      "</head>\n<body>\n"
      f"  {render_header(f'Folder: {title}', extra_nav=extra_nav)}\n"
      "  <main>\n"
      '    <ul class="file-list">\n'
      + "\n".join(f"      {item}" for item in items_html)
      + "\n    </ul>\n  </main>\n</body>\n</html>\n"
    )
    index_path.write_text(page, encoding="utf-8")


def main() -> None:
  if not MANIFEST_FILE.exists():
    print("No books_manifest.json found; nothing to rewrite.")
    return
  manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
  build_manifest_indices(manifest)
  print(f"Generated collapsible tree and folder indices for {len(manifest)} manifest entries.")


if __name__ == "__main__":
  main()
