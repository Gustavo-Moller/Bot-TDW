import argparse
import os
import zipfile

EXCLUDE_NAMES = {"config_local.py", "token_local.txt"}
EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "data"}
EXCLUDE_EXTENSIONS = {".pyc"}


def _should_include_file(name: str) -> bool:
    if name in EXCLUDE_NAMES:
        return False
    _, ext = os.path.splitext(name)
    return ext not in EXCLUDE_EXTENSIONS


def build_zip(base_dir: str, out_path: str) -> str:
    base_dir = os.path.abspath(base_dir)
    out_path = os.path.abspath(out_path)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(base_dir):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            for name in files:
                if not _should_include_file(name):
                    continue
                full_path = os.path.join(root, name)
                arcname = os.path.relpath(full_path, base_dir)
                zf.write(full_path, arcname)
    return out_path


def main() -> None:
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    default_base = os.path.join(repo_root, "vertra_upload")
    default_out = os.path.join(repo_root, "vertra_upload.zip")

    parser = argparse.ArgumentParser(description="Build Vertra upload zip")
    parser.add_argument("--base", default=default_base, help="Base folder (default: vertra_upload)")
    parser.add_argument("--out", default=default_out, help="Output zip path")
    args = parser.parse_args()

    output = build_zip(args.base, args.out)
    print(output)


if __name__ == "__main__":
    main()
