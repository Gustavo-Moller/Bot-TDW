import argparse
import os
import shutil
from pathlib import Path

EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv"}
EXCLUDE_EXTENSIONS = {".pyc"}
EXCLUDE_NAMES = {".DS_Store"}
ROOT_FILES = ("main.py", "config.py", "requirements.txt")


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
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            for name in files:
                if not _should_include_file(name):
                    continue
                dest_path = Path(root) / name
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


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    src_app = repo_root / "app"
    dest_root = repo_root / "vertra_upload"
    dest_app = dest_root / "app"

    parser = argparse.ArgumentParser(description="Sync app to vertra_upload/app")
    parser.add_argument("--clean", action="store_true", help="Remove extra files in vertra_upload/app")
    parser.add_argument("--root", action="store_true", help="Copy main/config/requirements to vertra_upload")
    args = parser.parse_args()

    copied = _sync_tree(src_app, dest_app, args.clean)
    root_copied = _sync_root_files(repo_root, dest_root, args.root)
    print(f"Synced {copied} files to {dest_app}")
    if args.root:
        print(f"Synced {root_copied} root files to {dest_root}")


if __name__ == "__main__":
    main()
