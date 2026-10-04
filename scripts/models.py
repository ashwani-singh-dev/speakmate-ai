#!/usr/bin/env python3
"""SpeakMate AI model manager (stdlib only).

Downloads are always an explicit action: every download shows its size, licence
and the free disk space, and asks for confirmation unless --yes is passed.
Files are verified against published checksums and moved into place atomically.

Usage:
  python3 scripts/models.py list
  python3 scripts/models.py status
  python3 scripts/models.py download whisper-base.en piper-en_US-ljspeech-medium
  python3 scripts/models.py download --recommended
  python3 scripts/models.py remove piper-en_US-kristin-medium
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = REPO_ROOT / "apps" / "api" / "app" / "model_catalog.json"
DEFAULT_MODELS_DIR = REPO_ROOT / "models"
# Keep this much space free after a download, so the system stays healthy.
DISK_SAFETY_MARGIN_BYTES = 2 * 1024**3
CHUNK = 1024 * 256


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def load_catalog() -> list[dict]:
    with CATALOG_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)["models"]


def models_dir() -> Path:
    raw = os.environ.get("SPEAKMATE_MODELS_DIR")
    return Path(raw).expanduser().resolve() if raw else DEFAULT_MODELS_DIR


def safe_target(base: Path, relative: str) -> Path:
    """Resolve a catalog path inside the models directory (no traversal)."""
    target = (base / relative).resolve()
    if base.resolve() not in target.parents:
        raise ValueError(f"Refusing path outside models dir: {relative}")
    return target


def is_installed(model: dict, base: Path) -> bool:
    return all(safe_target(base, f["path"]).is_file() for f in model["files"])


def total_size(model: dict) -> int:
    return sum(f["size_bytes"] for f in model["files"])


def cmd_list(args: argparse.Namespace) -> int:
    base = models_dir()
    print(f"Models directory: {base}\n")
    for m in load_catalog():
        mark = "installed" if is_installed(m, base) else "-"
        rec = " (recommended)" if m.get("recommended") else ""
        print(f"  {m['id']:<32} {m['kind'].upper():<4} {human(total_size(m)):>9}  {mark:<10} {m['title']}{rec}")
        print(f"  {'':<32} licence: {m['license']}")
    print("\nLanguage models are managed by Ollama: `ollama list`, `ollama pull <model>`.")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    base = models_dir()
    usage = shutil.disk_usage(base if base.exists() else REPO_ROOT)
    print(f"Models directory: {base}")
    print(f"Free disk space:  {human(usage.free)}")
    installed = [m for m in load_catalog() if is_installed(m, base)]
    if not installed:
        print("No speech models installed. Run: python3 scripts/models.py download --recommended")
        return 0
    for m in installed:
        print(f"  ✓ {m['id']} ({human(total_size(m))})")
    return 0


def verify(path: Path, spec: dict) -> bool:
    algo = "sha256" if "sha256" in spec else "md5"
    expected = spec[algo]
    digest = hashlib.new(algo)
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest() == expected


def download_file(spec: dict, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(spec["url"], headers={"User-Agent": "speakmate-model-manager/1"})
    with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:
        done = 0
        size = spec["size_bytes"]
        while block := response.read(CHUNK):
            out.write(block)
            done += len(block)
            if sys.stdout.isatty():
                pct = min(100, done * 100 // max(size, 1))
                print(f"\r    {target.name}: {pct:3d}% of {human(size)}", end="", flush=True)
    if sys.stdout.isatty():
        print()
    if not verify(partial, spec):
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"Checksum mismatch for {target.name}; the file was discarded.")
    partial.replace(target)


def cmd_download(args: argparse.Namespace) -> int:
    catalog = {m["id"]: m for m in load_catalog()}
    ids = [m["id"] for m in catalog.values() if m.get("recommended")] if args.recommended else args.ids
    if not ids:
        print("Nothing to download. Pass model ids or --recommended. See `list`.")
        return 2
    unknown = [i for i in ids if i not in catalog]
    if unknown:
        print(f"Unknown model id(s): {', '.join(unknown)}. See `python3 scripts/models.py list`.")
        return 2

    base = models_dir()
    base.mkdir(parents=True, exist_ok=True)
    todo = [catalog[i] for i in ids if not is_installed(catalog[i], base)]
    for i in ids:
        if is_installed(catalog[i], base):
            print(f"  ✓ {i} is already installed")
    if not todo:
        return 0

    needed = sum(total_size(m) for m in todo)
    free = shutil.disk_usage(base).free
    print("\nAbout to download:")
    for m in todo:
        print(f"  • {m['id']} — {human(total_size(m))} — licence: {m['license']}")
    print(f"\nTotal: {human(needed)}   Free disk space: {human(free)}   Destination: {base}")
    if free - needed < DISK_SAFETY_MARGIN_BYTES:
        print(f"Not enough free space (keeping a {human(DISK_SAFETY_MARGIN_BYTES)} safety margin). Aborting.")
        return 1
    if not args.yes:
        if not sys.stdin.isatty():
            print("Refusing to download without confirmation. Re-run with --yes to confirm.")
            return 1
        answer = input("Proceed? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Cancelled. Nothing was downloaded.")
            return 1

    for m in todo:
        print(f"\n  ↓ {m['id']}")
        for spec in m["files"]:
            target = safe_target(base, spec["path"])
            if target.is_file() and verify(target, spec):
                continue
            download_file(spec, target)
        print(f"  ✓ {m['id']} installed and verified")
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    catalog = {m["id"]: m for m in load_catalog()}
    base = models_dir()
    for model_id in args.ids:
        model = catalog.get(model_id)
        if model is None:
            print(f"Unknown model id: {model_id}")
            return 2
        for spec in model["files"]:
            safe_target(base, spec["path"]).unlink(missing_ok=True)
        print(f"  ✗ removed {model_id}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage SpeakMate AI speech models.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="show the catalog").set_defaults(func=cmd_list)
    sub.add_parser("status", help="show installed models and free space").set_defaults(func=cmd_status)
    dl = sub.add_parser("download", help="download and verify models")
    dl.add_argument("ids", nargs="*")
    dl.add_argument("--recommended", action="store_true", help="download the recommended default set")
    dl.add_argument("--yes", action="store_true", help="confirm without an interactive prompt")
    dl.set_defaults(func=cmd_download)
    rm = sub.add_parser("remove", help="delete installed model files")
    rm.add_argument("ids", nargs="+")
    rm.set_defaults(func=cmd_remove)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
