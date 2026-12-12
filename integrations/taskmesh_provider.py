#!/usr/bin/env python3
"""TaskMesh process Provider: forward ECDICT read or write vocabulary exports to stdout."""
import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.environ.get("ECDICT_API_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--book", choices=("write", "read"), default="write")
    args = parser.parse_args()
    endpoint = "write-review" if args.book == "write" else "read-vocabulary"
    url = args.base_url.rstrip("/") + f"/api/integrations/taskmesh/{endpoint}"
    request = Request(url, headers={"Accept": "application/json"})
    # This Provider only calls the local ECDICT service; never route it through
    # a system or environment-configured HTTP proxy.
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=args.timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        # Include the response body: FastAPI's 404 detail often identifies
        # whether an old server process or a wrong application handled the URL.
        try:
            body = exc.read().decode("utf-8", errors="replace").strip()
        except Exception:
            body = ""
        detail = f"HTTP {exc.code} {exc.reason} for GET {url}"
        if body:
            detail += f"; response: {body}"
        print(f"ECDICT TaskMesh Provider failed: {detail}", file=sys.stderr)
        return 1
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"ECDICT TaskMesh Provider failed for GET {url}: {exc}", file=sys.stderr)
        return 1

    expected_provider = "ecdict-write-review" if args.book == "write" else "ecdict-read-vocabulary"
    if payload.get("protocol_version") != 2 or payload.get("provider") != expected_provider:
        print(f"ECDICT returned an unexpected TaskMesh Provider payload from GET {url}.", file=sys.stderr)
        return 1
    if not isinstance(payload.get("tasks"), list):
        print("ECDICT Provider payload is missing the tasks array.", file=sys.stderr)
        return 1
    # Provider output is consumed by TaskMesh as UTF-8 from redirected pipes.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
