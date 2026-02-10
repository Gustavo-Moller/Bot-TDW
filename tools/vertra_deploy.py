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


def _search_upwards(start_dir: str, filename: str) -> str | None:
    current = os.path.abspath(start_dir)
    while True:
        candidate = os.path.join(current, filename)
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _find_dotenv() -> str | None:
    for start_dir in {os.getcwd(), os.path.dirname(os.path.abspath(__file__))}:
        path = _search_upwards(start_dir, ".env")
        if path:
            return path
    return None


def _load_dotenv_fallback(path: str) -> None:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError:
        return


def _load_dotenv() -> None:
    path = _find_dotenv()
    if not path:
        return
    try:
        from dotenv import load_dotenv
    except Exception:
        _load_dotenv_fallback(path)
        return
    load_dotenv(path, override=True)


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


def _build_headers(
    api_key: str, content_type: str | None = None, header_name: str | None = None, prefix: str | None = None
) -> dict[str, str]:
    header_name = (header_name or os.getenv("VERTRA_AUTH_HEADER", "Authorization")).strip()
    prefix = (prefix if prefix is not None else os.getenv("VERTRA_AUTH_PREFIX", "Bearer")).strip()
    headers: dict[str, str] = {}
    if content_type:
        headers["Content-Type"] = content_type
    if api_key:
        token = f"{prefix} {api_key}".strip() if prefix else api_key.strip()
        headers[header_name] = token
    return headers


def _auth_fallbacks() -> list[tuple[str, str]]:
    return [
        ("Authorization", "Bearer"),
        ("Authorization", ""),
        ("X-API-Key", ""),
        ("X-API-Key", "Bearer"),
    ]


def _is_auth_error(exc: Exception) -> bool:
    text = str(exc)
    return " 401 " in text or " 403 " in text


def _auth_candidates(configured_header: str, configured_prefix: str) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    ordered: list[tuple[str, str]] = []
    first = ((configured_header or "Authorization").strip(), (configured_prefix or "").strip())
    if first not in seen:
        seen.add(first)
        ordered.append(first)
    for pair in _auth_fallbacks():
        if pair in seen:
            continue
        seen.add(pair)
        ordered.append(pair)
    return ordered


def _request(method: str, url: str, headers: dict[str, str], data: bytes | None) -> dict:
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            status_code = resp.status
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} failed: {exc.code} {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{method} {url} failed: {exc}") from exc
    if not body:
        return {"_http_status": status_code, "raw": ""}
    try:
        payload = json.loads(body)
        if isinstance(payload, dict):
            payload["_http_status"] = status_code
            return payload
        return {"_http_status": status_code, "raw": payload}
    except json.JSONDecodeError:
        return {"_http_status": status_code, "raw": body}


def _test_auth(
    api_base: str,
    app_id: str,
    api_key: str,
    content_type: str | None,
    commit_url: str,
    verbose: bool,
) -> tuple[bool, str, str]:
    test_url = f"{api_base}/v1/apps/{app_id}/files"
    candidates = _auth_fallbacks()
    for idx, (candidate_header, candidate_prefix) in enumerate(candidates):
        headers = _build_headers(api_key, content_type, candidate_header, candidate_prefix)
        try:
            response = _request("GET", test_url, headers, None)
        except Exception as exc:
            if verbose:
                debug = {
                    "attempt": idx + 1,
                    "test_url": test_url,
                    "auth_header": candidate_header,
                    "auth_prefix": candidate_prefix,
                    "api_key_len": len(api_key or ""),
                    "error": str(exc),
                }
                print(json.dumps(debug, indent=2, ensure_ascii=False))
            if " 403 " not in str(exc) and " 401 " not in str(exc):
                return False, candidate_header, candidate_prefix
            continue
        status = response.get("status")
        if status == "success":
            if verbose:
                print(
                    json.dumps(
                        {
                            "test_url": test_url,
                            "auth_header": candidate_header,
                            "auth_prefix": candidate_prefix,
                            "status": status,
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            return True, candidate_header, candidate_prefix
        if verbose:
            print(
                json.dumps(
                    {
                        "test_url": test_url,
                        "auth_header": candidate_header,
                        "auth_prefix": candidate_prefix,
                        "status": status,
                        "response": response,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
    return False, "", ""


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
    _load_dotenv()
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
    parser.add_argument(
        "--commit-path",
        default=os.getenv("VERTRA_COMMIT_PATH", "/v1/apps/{id}/commits"),
        help="Commit endpoint path (supports {id} or {app_id})",
    )
    parser.add_argument("--message", default=os.getenv("VERTRA_COMMIT_MESSAGE", ""), help="Commit message")
    parser.add_argument("--version", default=os.getenv("VERTRA_COMMIT_VERSION", ""), help="Commit version")
    parser.add_argument(
        "--version-increment",
        default=os.getenv("VERTRA_COMMIT_VERSION_INCREMENT", ""),
        help="Commit version increment",
    )
    parser.add_argument("--no-restart", action="store_true", help="Skip restart after commit")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print response details",
        default=_env_bool("VERTRA_VERBOSE", False),
    )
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
    commit_path = args.commit_path
    if commit_path.startswith("http"):
        commit_url = commit_path
    else:
        commit_path = commit_path.lstrip("/")
        commit_url = f"{api_base}/{commit_path}"
    commit_url = commit_url.replace("{id}", args.app_id).replace("{app_id}", args.app_id)
    if "restart=" not in commit_url:
        join_char = "&" if "?" in commit_url else "?"
        commit_url = f"{commit_url}{join_char}restart={restart_value}"
        response = None
    used_header = ""
    used_prefix = ""
    content_type = f"multipart/form-data; boundary={boundary}"
    configured_header = os.getenv("VERTRA_AUTH_HEADER", "Authorization")
    configured_prefix = os.getenv("VERTRA_AUTH_PREFIX", "Bearer")
    errors: list[dict[str, str]] = []
    for candidate_header, candidate_prefix in _auth_candidates(configured_header, configured_prefix):
        headers = _build_headers(args.api_key, content_type, candidate_header, candidate_prefix)
        try:
            response = _request("POST", commit_url, headers, body)
            used_header = candidate_header
            used_prefix = candidate_prefix
            break
        except Exception as exc:
            errors.append(
                {
                    "auth_header": candidate_header,
                    "auth_prefix": candidate_prefix,
                    "error": str(exc),
                }
            )
            if args.verbose:
                debug = {
                    "app_id": args.app_id,
                    "api_base": api_base,
                    "commit_url": commit_url,
                    "auth_header": candidate_header,
                    "auth_prefix": candidate_prefix,
                    "api_key_len": len(args.api_key or ""),
                    "error": str(exc),
                }
                print(json.dumps(debug, indent=2, ensure_ascii=False))
            if not _is_auth_error(exc):
                raise
            continue

    if response is None:
        raise RuntimeError(
            "Falha ao autenticar/enviar commit na Vertra. "
            f"Tentativas: {json.dumps(errors, ensure_ascii=False)}"
        )

    status = response.get("status") or "unknown"
    http_status = response.get("_http_status")
    if status == "unknown" and isinstance(http_status, int) and 200 <= http_status < 300:
        status = "success"
    if args.verbose:
        redacted = {
            "app_id": args.app_id,
            "api_base": api_base,
            "commit_url": commit_url,
            "auth_header": used_header,
            "auth_prefix": used_prefix,
            "api_key_len": len(args.api_key or ""),
            "response": response,
        }
        print(json.dumps(redacted, indent=2, ensure_ascii=False))
    print(f"Commit upload: {status}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

