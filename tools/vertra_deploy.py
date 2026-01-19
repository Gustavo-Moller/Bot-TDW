import argparse
import json
import os
import uuid
import zipfile
import urllib.error
import urllib.request

EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "data"}
EXCLUDE_EXTENSIONS = {".pyc"}
EXCLUDE_NAMES = {".DS_Store", ".env", "config_local.py", "token_local.txt"}


def _should_include_file(name: str) -> bool:
    if name in EXCLUDE_NAMES:
        return False
    _, ext = os.path.splitext(name)
    return ext not in EXCLUDE_EXTENSIONS


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _build_zip(base_dir: str, out_path: str) -> str:
    base_dir = os.path.abspath(base_dir)
    out_path = os.path.abspath(out_path)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, dirnames, filenames in os.walk(base_dir):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for filename in filenames:
                if not _should_include_file(filename):
                    continue
                full_path = os.path.join(root, filename)
                arcname = os.path.relpath(full_path, base_dir)
                zf.write(full_path, arcname)
    return out_path


def _build_headers(api_key: str, content_type: str | None = None) -> dict[str, str]:
    header_name = os.getenv("VERTRA_AUTH_HEADER", "Authorization").strip()
    prefix = os.getenv("VERTRA_AUTH_PREFIX", "Bearer ").strip()
    headers: dict[str, str] = {}
    if content_type:
        headers["Content-Type"] = content_type
    if api_key:
        token = f"{prefix} {api_key}".strip()
        headers[header_name] = token
    return headers


def _request(method: str, url: str, headers: dict[str, str], data: bytes | None) -> dict:
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} failed: {exc.code} {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{method} {url} failed: {exc}") from exc
    if not body:
        return {}
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"raw": body}


def _encode_multipart(fields: dict[str, str], file_field: str, filename: str, data: bytes) -> tuple[str, bytes]:
    boundary = f"----VertraDeploy{uuid.uuid4().hex}"
    body = bytearray()
    for name, value in fields.items():
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(value.encode("utf-8"))
        body.extend(b"\r\n")
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'.encode("utf-8")
    )
    body.extend(b"Content-Type: application/zip\r\n\r\n")
    body.extend(data)
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))
    return boundary, bytes(body)


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy zip commit to Vertra Cloud via API")
    parser.add_argument("--base", default="vertra_upload", help="Base directory to zip")
    parser.add_argument(
        "--zip",
        dest="zip_path",
        default=os.getenv("VERTRA_COMMIT_FILE", "vertra_upload.zip"),
        help="Zip path to upload",
    )
    parser.add_argument("--no-build", action="store_true", help="Skip building zip")
    parser.add_argument("--app-id", default=os.getenv("VERTRA_APP_ID", ""), help="Vertra app id")
    parser.add_argument("--api-key", default=os.getenv("VERTRA_API_KEY", ""), help="Vertra API key")
    parser.add_argument("--api-base", default=os.getenv("VERTRA_API_BASE", "https://api.vertracloud.app"))
    parser.add_argument("--message", default=os.getenv("VERTRA_COMMIT_MESSAGE", ""), help="Commit message")
    parser.add_argument("--version", default=os.getenv("VERTRA_COMMIT_VERSION", ""), help="Commit version")
    parser.add_argument(
        "--version-increment",
        default=os.getenv("VERTRA_COMMIT_VERSION_INCREMENT", ""),
        help="Commit version increment",
    )
    parser.add_argument("--no-restart", action="store_true", help="Skip restart after commit")
    args = parser.parse_args()

    if not args.app_id:
        print("Missing app id. Set VERTRA_APP_ID or use --app-id.")
        return 1
    if not args.api_key:
        print("Missing API key. Set VERTRA_API_KEY or use --api-key.")
        return 1

    zip_path = os.path.abspath(args.zip_path)
    if not args.no_build:
        base_dir = os.path.abspath(args.base)
        if not os.path.isdir(base_dir):
            print(f"Base directory not found: {base_dir}")
            return 1
        _build_zip(base_dir, zip_path)
    if not os.path.isfile(zip_path):
        print(f"Zip file not found: {zip_path}")
        return 1

    with open(zip_path, "rb") as f:
        zip_data = f.read()

    fields = {}
    if args.message:
        fields["message"] = args.message
    if args.version:
        fields["version"] = args.version
    if args.version_increment:
        fields["version_increment"] = args.version_increment

    restart_flag = _env_bool("VERTRA_COMMIT_RESTART", True)
    if args.no_restart:
        restart_flag = False
    restart_value = "true" if restart_flag else "false"

    api_base = args.api_base.rstrip("/")
    boundary, body = _encode_multipart(fields, "file", os.path.basename(zip_path), zip_data)
    headers = _build_headers(args.api_key, f"multipart/form-data; boundary={boundary}")
    commit_url = f"{api_base}/v1/apps/{args.app_id}/commit?restart={restart_value}"
    response = _request("POST", commit_url, headers, body)
    status = response.get("status", "unknown")
    print(f"Commit upload: {status}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
