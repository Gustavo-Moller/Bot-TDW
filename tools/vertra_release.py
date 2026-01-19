import argparse
import subprocess
import sys
from pathlib import Path


def _run(cmd: list[str], cwd: Path) -> None:
    print(f"> {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd, check=False)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync -> build -> deploy in one command (Vertra)."
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove extra files in synced folders under vertra_upload.",
    )
    parser.add_argument(
        "--root",
        action="store_true",
        help="Copy main/config/requirements to vertra_upload.",
    )
    args, deploy_args = parser.parse_known_args()

    repo_root = Path(__file__).resolve().parents[1]
    tools_dir = repo_root / "tools"
    sync_script = tools_dir / "sync_vertra_upload.py"
    build_script = tools_dir / "build_vertra_zip.py"
    deploy_script = tools_dir / "vertra_deploy.py"

    sync_cmd = [sys.executable, str(sync_script)]
    if args.clean:
        sync_cmd.append("--clean")
    if args.root:
        sync_cmd.append("--root")
    _run(sync_cmd, repo_root)

    build_cmd = [sys.executable, str(build_script)]
    _run(build_cmd, repo_root)

    deploy_cmd = [sys.executable, str(deploy_script)]
    if "--no-build" not in deploy_args:
        deploy_cmd.append("--no-build")
    deploy_cmd.extend(deploy_args)
    _run(deploy_cmd, repo_root)


if __name__ == "__main__":
    main()
