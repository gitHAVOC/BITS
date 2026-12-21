import argparse
import os
import requests

VERSION_FILE = os.getenv("VERSION_FILE", "data/current_version.txt")
BACKUP_FILE = os.getenv("BACKUP_FILE", "data/previous_version.txt")


def write_file(path: str, value: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(value)


def read_file(path: str, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as file:
        return file.read().strip()


def verify(url: str, expected_version: str) -> None:
    response = requests.get(f"{url.rstrip('/')}/health", timeout=5)
    response.raise_for_status()
    result = response.json()
    if result.get("status") != "UP":
        raise RuntimeError("Application health check failed: status != UP")
    if result.get("version") != expected_version:
        raise RuntimeError(
            f"Deployed version ({result.get('version')}) does not match expected ({expected_version})"
        )
    print("Verification successful:", result)


def rollback(url: str | None = None) -> None:
    previous = read_file(BACKUP_FILE)
    if previous is None:
        raise RuntimeError("Previous version backup is unavailable")
    write_file(VERSION_FILE, previous)
    print(f"Restored previous version: {previous}")
    if url:
        try:
            verify(url, previous)
        except Exception as exc:
            print(f"Warning: Post-rollback health check could not confirm endpoint: {exc}")


def deploy(version: str, url: str) -> None:
    previous = read_file(VERSION_FILE, "v1")
    write_file(BACKUP_FILE, previous)
    try:
        write_file(VERSION_FILE, version)
        verify(url, version)
        print(f"Deployment successful: {version}")
    except Exception:
        print("Deployment verification failed. Initiating rollback...")
        rollback(url)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deployment & Rollback Controller")
    parser.add_argument("action", choices=["deploy", "rollback"])
    parser.add_argument("--version", default="v2")
    parser.add_argument("--url", default="http://127.0.0.1:9000")
    args = parser.parse_args()

    if args.action == "deploy":
        deploy(args.version, args.url)
    else:
        rollback(args.url)
