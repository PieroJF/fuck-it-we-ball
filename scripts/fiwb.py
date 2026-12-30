#!/usr/bin/env python3
"""FIWB local helper. One JSON request on stdin, one JSON response on stdout."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

# Isolated Python (-I) deliberately omits the script's directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))


def _object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def _invalid_constant(_: str) -> None:
    raise ValueError("Non-finite number")


def _finite(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite number")
    return number


def parse_request(data: bytes) -> dict:
    request = json.loads(data, object_pairs_hook=_object, parse_constant=_invalid_constant,
                         parse_float=_finite)
    if not isinstance(request, dict):
        raise ValueError("Expected one JSON object")
    return request


def dispatch(operation: str, request: dict) -> dict:
    if not isinstance(request, dict):
        raise ValueError("Expected one JSON object")
    if operation == "route":
        from fiwb_core.runtime import route
        return route(request)
    if operation == "close":
        from fiwb_core.git_gate import check_close
        return check_close(request)
    if operation == "resume":
        from fiwb_core.recovery import resume
        return resume(request)
    if operation == "scan" and set(request) == {"text"} and isinstance(request["text"], str):
        from fiwb_core.sources import scan
        return scan(request["text"])
    if operation == "schedule" and set(request) == {"tasks"} and isinstance(request["tasks"], list):
        from fiwb_core.planner import schedule
        return schedule(request["tasks"])
    if operation == "journal":
        from fiwb_core.journal import journal
        return journal(request)
    raise ValueError("Unknown operation or invalid request")


def main() -> int:
    try:
        if len(sys.argv) != 2:
            raise ValueError("Expected one operation")
        request = parse_request(sys.stdin.buffer.read())
        result = dispatch(sys.argv[1], request)
        encoded = json.dumps(result, allow_nan=False)
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        print('{"ok": false, "error": "invalid-request-or-contract"}')
        return 2
    except (ImportError, OSError):
        print('{"ok": false, "error": "helper-or-storage-unavailable"}')
        return 2
    print(encoded)
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
