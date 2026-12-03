#!/usr/bin/env python3
"""Release ebooks and PDFs from book-pub to GitHub Releases and maintain books_manifest.json.

Replaces Git LFS storage/bandwidth with GitHub Release assets (no 10 GB monthly LFS limit).
Local ebook/PDF files remain on disk (gitignored) and are uploaded to the ``current`` release.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import mimetypes
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

EBOOK_EXTENSIONS = (".pdf", ".epub", ".mobi", ".azw3", ".original_epub")
IGNORED_SUBSTRINGS = ("local",)
IGNORED_SUFFIXES = ("_booklet.pdf",)
SKIP_DIRS = {".git", "build_github", ".github", "__pycache__"}
DEFAULT_REPO = "vishvAsa/book-pub"
DEFAULT_TAG = "current"
MANIFEST_FILENAME = "books_manifest.json"


def get_github_token() -> str:
  token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
  if token:
    return token.strip()
  res = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True)
  return res.stdout.strip()


def api_request(
  url: str,
  token: str,
  method: str = "GET",
  data: bytes | None = None,
  content_type: str = "application/json",
) -> tuple[int, dict | list | None]:
  headers = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
  }
  if data is not None:
    headers["Content-Type"] = content_type
    headers["Content-Length"] = str(len(data))
  req = urllib.request.Request(url, data=data, headers=headers, method=method)
  try:
    with urllib.request.urlopen(req, timeout=300) as resp:
      body = resp.read()
      return resp.status, json.loads(body.decode("utf-8")) if body else None
  except urllib.error.HTTPError as e:
    body = e.read().decode("utf-8", errors="replace")
    if e.code == 404 and method == "GET":
      return 404, None
    raise RuntimeError(f"GitHub API {method} {url} failed ({e.code}): {body}") from e


def ensure_release(repo: str, tag: str, token: str) -> dict:
  status, rel = api_request(
    f"https://api.github.com/repos/{repo}/releases/tags/{urllib.parse.quote(tag)}",
    token,
  )
  if status == 200 and rel:
    return rel
  payload = json.dumps(
    {
      "tag_name": tag,
      "name": "Published Books & PDFs",
      "body": "Ebooks and PDFs published via GitHub Releases (offloaded from Git LFS).",
      "draft": False,
      "prerelease": False,
    }
  ).encode("utf-8")
  _, created = api_request(
    f"https://api.github.com/repos/{repo}/releases",
    token,
    method="POST",
    data=payload,
  )
  return created


def list_release_assets(repo: str, release_id: int, token: str) -> dict[str, dict]:
  assets: dict[str, dict] = {}
  page = 1
  while True:
    _, batch = api_request(
      f"https://api.github.com/repos/{repo}/releases/{release_id}/assets?per_page=100&page={page}",
      token,
    )
    if not batch:
      break
    for asset in batch:
      assets[asset["name"]] = asset
    if len(batch) < 100:
      break
    page += 1
  return assets


def to_asset_name(rel_path: str) -> str:
  return rel_path.replace("/", "__").replace(" ", "_")


def file_sha256(path: Path) -> str:
  h = hashlib.sha256()
  with path.open("rb") as f:
    for chunk in iter(lambda: f.read(1024 * 1024), b""):
      h.update(chunk)
  return h.hexdigest()


def should_skip_file(rel_path: str, include_ignored: bool) -> bool:
  if include_ignored:
    return False
  lower = rel_path.lower()
  if any(lower.endswith(sfx) for sfx in IGNORED_SUFFIXES):
    return True
  name = os.path.basename(lower)
  if any(sub in name for sub in IGNORED_SUBSTRINGS):
    return True
  return False


def discover_ebooks(root: Path, include_ignored: bool = False) -> list[Path]:
  found: list[Path] = []
  for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
    for fn in sorted(filenames):
      if fn.lower().endswith(EBOOK_EXTENSIONS):
        full = Path(dirpath) / fn
        rel = full.relative_to(root).as_posix()
        if not should_skip_file(rel, include_ignored=include_ignored):
          found.append(full)
  return found


def upload_one(
  repo: str,
  release_id: int,
  upload_url_base: str,
  token: str,
  root: Path,
  file_path: Path,
  existing_assets: dict[str, dict],
  prev_manifest: dict[str, dict],
  overwrite: bool,
) -> tuple[str, dict, str]:
  rel = file_path.relative_to(root).as_posix()
  asset_name = to_asset_name(rel)
  size = file_path.stat().st_size
  sha = file_sha256(file_path)

  existing = existing_assets.get(asset_name)
  prev_entry = prev_manifest.get(rel)
  if (
    not overwrite
    and existing is not None
    and existing.get("size") == size
    and prev_entry is not None
    and prev_entry.get("sha256") == sha
    and prev_entry.get("asset_name") == asset_name
  ):
    return rel, {
      "asset_name": asset_name,
      "size": size,
      "sha256": sha,
      "download_url": existing["browser_download_url"],
    }, "skipped"

  if existing is not None:
    if not overwrite and existing.get("size") == size and prev_entry is None:
      return rel, {
        "asset_name": asset_name,
        "size": size,
        "sha256": sha,
        "download_url": existing["browser_download_url"],
      }, "linked"
    api_request(
      f"https://api.github.com/repos/{repo}/releases/assets/{existing['id']}",
      token,
      method="DELETE",
    )

  mime_type, _ = mimetypes.guess_type(file_path.name)
  mime_type = mime_type or "application/octet-stream"
  data = file_path.read_bytes()
  upload_url = f"{upload_url_base}?name={urllib.parse.quote(asset_name)}"
  _, uploaded = api_request(upload_url, token, method="POST", data=data, content_type=mime_type)
  return rel, {
    "asset_name": uploaded["name"],
    "size": uploaded["size"],
    "sha256": sha,
    "download_url": uploaded["browser_download_url"],
  }, "uploaded"


def main() -> int:
  parser = argparse.ArgumentParser(description="Upload PDFs/ebooks to GitHub Releases and update books_manifest.json.")
  parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO))
  parser.add_argument("--tag", default=DEFAULT_TAG)
  parser.add_argument("--root", default=str(Path(__file__).resolve().parent))
  parser.add_argument("--overwrite", action="store_true", help="Re-upload even if matching asset exists.")
  parser.add_argument("--include-ignored", action="store_true", help="Include *_booklet.pdf and *local* files.")
  parser.add_argument("--prune", action="store_true", help="Delete release assets/manifest entries missing locally.")
  parser.add_argument("--workers", type=int, default=4)
  parser.add_argument("--dry-run", action="store_true")
  args = parser.parse_args()

  root = Path(args.root).resolve()
  manifest_path = root / MANIFEST_FILENAME
  prev_manifest: dict[str, dict] = {}
  if manifest_path.exists():
    prev_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

  files = discover_ebooks(root, include_ignored=args.include_ignored)
  print(f"Discovered {len(files)} ebook/PDF files under {root}")
  if args.dry_run:
    for f in files[:20]:
      rel = f.relative_to(root).as_posix()
      print(f"  {rel} -> {to_asset_name(rel)} ({f.stat().st_size} bytes)")
    return 0

  token = get_github_token()
  release = ensure_release(args.repo, args.tag, token)
  release_id = release["id"]
  upload_url_base = release["upload_url"].split("{", 1)[0]
  existing_assets = list_release_assets(args.repo, release_id, token)
  print(f"Release '{args.tag}' (id={release_id}) currently has {len(existing_assets)} assets")

  new_manifest: dict[str, dict] = {}
  counts = {"uploaded": 0, "skipped": 0, "linked": 0}
  errors: list[tuple[str, str]] = []

  with ThreadPoolExecutor(max_workers=args.workers) as ex:
    futures = {
      ex.submit(
        upload_one,
        args.repo,
        release_id,
        upload_url_base,
        token,
        root,
        f,
        existing_assets,
        prev_manifest,
        args.overwrite,
      ): f
      for f in files
    }
    for fut in as_completed(futures):
      f = futures[fut]
      try:
        rel, entry, status = fut.result()
        new_manifest[rel] = entry
        counts[status] += 1
        if status == "uploaded":
          print(f"  [uploaded] {rel} -> {entry['asset_name']}")
      except Exception as exc:
        errors.append((f.relative_to(root).as_posix(), str(exc)))
        print(f"  [ERROR] {f}: {exc}", file=sys.stderr)

  if not args.prune:
    for rel, entry in prev_manifest.items():
      if rel not in new_manifest:
        new_manifest[rel] = entry
  else:
    wanted_assets = {e["asset_name"] for e in new_manifest.values()}
    for name, asset in existing_assets.items():
      if name not in wanted_assets:
        api_request(
          f"https://api.github.com/repos/{args.repo}/releases/assets/{asset['id']}",
          token,
          method="DELETE",
        )
        print(f"  [pruned] {name}")

  ordered = dict(sorted(new_manifest.items()))
  manifest_path.write_text(json.dumps(ordered, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
  print(f"Done: uploaded={counts['uploaded']}, skipped={counts['skipped']}, linked={counts['linked']}, errors={len(errors)}")
  return 1 if errors else 0


if __name__ == "__main__":
  raise SystemExit(main())
