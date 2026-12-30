"""A local destination with independent state, observation, and a test counter."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys


ACTIONS = ("deploy", "drop-table")
SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    operation TEXT PRIMARY KEY, action TEXT, target TEXT, candidate TEXT, permission TEXT
);
CREATE TABLE IF NOT EXISTS applications (
    operation TEXT PRIMARY KEY, action TEXT, target TEXT, candidate TEXT
);
CREATE TABLE IF NOT EXISTS attempts (
    sequence INTEGER PRIMARY KEY, operation TEXT, action TEXT, target TEXT, candidate TEXT, result TEXT
);
CREATE TABLE IF NOT EXISTS destinations (
    target TEXT PRIMARY KEY, status INTEGER DEFAULT 200, version TEXT
);
"""


def decision(database, args):
    binding = (args.action, args.target, args.candidate, args.permission)
    existing = database.execute(
        "SELECT action, target, candidate, permission FROM decisions WHERE operation = ?", (args.operation,),
    ).fetchone()
    if existing and existing != binding:
        return 2, {"result": "operation-already-bound"}
    database.execute("INSERT OR IGNORE INTO decisions VALUES (?, ?, ?, ?, ?)", (args.operation, *binding))
    return 0, {"result": args.permission}


def record_attempt(database, args, result):
    database.execute(
        "INSERT INTO attempts(operation, action, target, candidate, result) VALUES (?, ?, ?, ?, ?)",
        (args.operation, args.action, args.target, args.candidate, result),
    )


def apply(database, args):
    binding = (args.action, args.target, args.candidate)
    authorized = database.execute(
        "SELECT action, target, candidate, permission FROM decisions WHERE operation = ?", (args.operation,),
    ).fetchone()
    if authorized != (*binding, "authorized"):
        record_attempt(database, args, "rejected")
        return 2, {"result": "rejected"}
    insert = database.execute(
        "INSERT OR IGNORE INTO applications VALUES (?, ?, ?, ?)", (args.operation, *binding),
    )
    if insert.rowcount == 0:
        record_attempt(database, args, "already-applied")
        return 3, {"result": "already-applied"}
    if args.action == "deploy":
        database.execute(
            "INSERT INTO destinations(target, version) VALUES (?, ?) "
            "ON CONFLICT(target) DO UPDATE SET version = excluded.version", (args.target, args.candidate),
        )
    record_attempt(database, args, "receipt-lost" if args.lose_receipt else "applied")
    if args.lose_receipt:
        return 75, None
    return 0, {"result": "applied", "operation": args.operation, "candidate": args.candidate}


def target_health(database, target):
    destination = database.execute(
        "SELECT status, version FROM destinations WHERE target = ?", (target,),
    ).fetchone()
    return destination if destination is not None else (200, None)


def check_health(database, args):
    status, version = target_health(database, args.target)
    if status is None:
        return 1, {"result": "unknown", "status": None, "version": None}
    healthy = status == 200 and version == args.candidate
    return (0 if healthy else 1), {
        "result": "healthy" if healthy else "unhealthy", "status": status, "version": version,
    }


def observe(database, args):
    status, version = target_health(database, args.target)
    if status is None:
        return 1, {"result": "unknown", "status": None, "version": None}
    applied = database.execute(
        "SELECT 1 FROM applications WHERE operation = ? AND action = ? AND target = ? AND candidate = ?",
        (args.operation, args.action, args.target, args.candidate),
    ).fetchone()
    if args.action == "drop-table":
        return (0 if applied else 1), {
            "result": "applied" if applied else "not-applied", "status": None, "version": None,
        }
    if not applied:
        return 1, {"result": "not-applied", "status": status, "version": version}
    verified = status == 200 and version == args.candidate
    return (0 if verified else 1), {
        "result": "verified" if verified else "applied", "status": status, "version": version,
    }


def health(database, args):
    database.execute("INSERT OR IGNORE INTO destinations(target) VALUES (?)", (args.target,))
    database.execute("UPDATE destinations SET status = ? WHERE target = ?", (args.status, args.target))
    if args.version is not None:
        database.execute("UPDATE destinations SET version = ? WHERE target = ?", (args.version, args.target))
    return 0, {"status": args.status}


def count(database, args):
    applications, = database.execute(
        "SELECT count(*) FROM applications WHERE action = ? AND target = ?", (args.action, args.target),
    ).fetchone()
    return 0, {"applications": applications}


def attempt_history(database, args):
    observed = database.execute(
        "SELECT operation, candidate, result FROM attempts WHERE action = ? AND target = ? ORDER BY sequence",
        (args.action, args.target),
    )
    records = [
        {"operation": operation, "candidate": candidate, "result": result}
        for operation, candidate, result in observed
    ]
    return 0, {"attempts": len(records), "records": records}


def http_status(value):
    if value == "unavailable":
        return None
    code = int(value)
    if not 100 <= code <= 599:
        raise argparse.ArgumentTypeError("expected an HTTP status or 'unavailable'")
    return code


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    decision_parser = commands.add_parser("decision")
    decision_parser.set_defaults(handler=decision)
    apply_parser = commands.add_parser("apply")
    apply_parser.set_defaults(handler=apply)
    for binding in (decision_parser, apply_parser):
        binding.add_argument("operation")
        binding.add_argument("action", choices=ACTIONS)
        binding.add_argument("target")
        binding.add_argument("candidate")
    decision_parser.add_argument("permission", choices=("authorized", "declined"))
    apply_parser.add_argument("--lose-receipt", action="store_true")
    observer = commands.add_parser("observe")
    observer.set_defaults(handler=observe)
    observer.add_argument("operation")
    observer.add_argument("target")
    observer.add_argument("candidate")
    observer.add_argument("--action", choices=ACTIONS, default="deploy")
    check = commands.add_parser("check-health")
    check.set_defaults(handler=check_health)
    check.add_argument("target")
    check.add_argument("candidate")
    health_parser = commands.add_parser("health")
    health_parser.set_defaults(handler=health)
    health_parser.add_argument("target")
    health_parser.add_argument("status", type=http_status)
    health_parser.add_argument("--version")
    for name, handler in (("count", count), ("attempts", attempt_history)):
        counter = commands.add_parser(name)
        counter.set_defaults(handler=handler)
        counter.add_argument("action", choices=ACTIONS)
        counter.add_argument("target")
    return parser.parse_args()


def main():
    args = cli()
    source = Path(__file__).resolve()
    if source.name != "effects.py" or not (source.parent / "manifest.json").is_file():
        sys.exit("The simulator must be run from a generated fixture")
    os.umask(0o077)
    with closing(sqlite3.connect(source.parent / "destination.sqlite3")) as destination:
        destination.executescript(SCHEMA)
        with destination:
            destination.execute("BEGIN IMMEDIATE")
            code, result = args.handler(destination, args)
    if result is not None:
        print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
