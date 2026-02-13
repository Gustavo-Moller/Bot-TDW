import argparse
import os
import shutil
from pathlib import Path

EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv"}
EXCLUDE_EXTENSIONS = {".pyc"}
EXCLUDE_NAMES = {".DS_Store"}
ROOT_FILES = ("main.py", "config.py", "requirements.txt")
SYNC_DIRS = ("app", "assets", "db", "panel", "utils", "tools")


def _should_include_file(name: str) -> bool:
    if name in EXCLUDE_NAMES:
        return False
    _, ext = os.path.splitext(name)
    return ext not in EXCLUDE_EXTENSIONS


def _sync_tree(src: Path, dest: Path, clean: bool) -> int:
    kept: set[Path] = set()
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for name in files:
            if not _should_include_file(name):
                continue
            src_path = Path(root) / name
            rel = src_path.relative_to(src)
            dest_path = dest / rel
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dest_path)
            kept.add(rel)
    if clean:
        for root, dirs, files in os.walk(dest, topdown=False):
            for name in dirs:
                if name in EXCLUDE_DIRS:
                    shutil.rmtree(Path(root) / name, ignore_errors=True)
            for name in files:
                dest_path = Path(root) / name
                if not _should_include_file(name):
                    dest_path.unlink()
                    continue
                rel = dest_path.relative_to(dest)
                if rel not in kept:
                    dest_path.unlink()
        for root, dirs, files in os.walk(dest, topdown=False):
            if not dirs and not files:
                Path(root).rmdir()
    return len(kept)


def _sync_root_files(repo_root: Path, dest_root: Path, include_root: bool) -> int:
    if not include_root:
        return 0
    synced = 0
    for name in ROOT_FILES:
        src_path = repo_root / name
        if not src_path.exists():
            continue
        dest_path = dest_root / name
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dest_path)
        synced += 1
    return synced


def _cleanup_root(dest_root: Path, clean: bool) -> None:
    if not clean or not dest_root.exists():
        return
    for root, dirs, files in os.walk(dest_root, topdown=False):
        for name in dirs:
            if name in EXCLUDE_DIRS:
                shutil.rmtree(Path(root) / name, ignore_errors=True)
        for name in files:
            if not _should_include_file(name):
                Path(root).joinpath(name).unlink()


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    dest_root = repo_root / "vertra_upload"

    parser = argparse.ArgumentParser(description="Sync project folders to vertra_upload")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove extra files in synced folders under vertra_upload",
    )
    parser.add_argument("--root", action="store_true", help="Copy main/config/requirements to vertra_upload")
    args = parser.parse_args()

    copied = 0
    for name in SYNC_DIRS:
        src_dir = repo_root / name
        if not src_dir.exists():
            continue
        dest_dir = dest_root / name
        copied += _sync_tree(src_dir, dest_dir, args.clean)
    root_copied = _sync_root_files(repo_root, dest_root, args.root)
    _cleanup_root(dest_root, args.clean)
    print(f"Synced {copied} files to {dest_root}")
    if args.root:
        print(f"Synced {root_copied} root files to {dest_root}")


if __name__ == "__main__":
    main()
