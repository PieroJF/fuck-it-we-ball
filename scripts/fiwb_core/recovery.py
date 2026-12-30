"""Produce a read-only queue from an approved journal and the current plan."""

from __future__ import annotations

from .git_gate import check_history
from .journal import _bookkept, _go_allows, journal
from .planner import STOP_STATES, schedule
from .sources import scan

INPUT = {"root", "plan", "state_dir", "owner", "text", "annotations"}
ANNOTATIONS = {"deps", "unblocks", "urgent", "sev", "stop", "resolution"}


def _status(name: str, **extra: object) -> dict:
    return {"ok": False, "status": name, "ready": [], **extra}


def _annotate(task: dict, addition: dict) -> dict:
    """Controller inferences may add requirements, never grant completion."""
    if not isinstance(addition, dict) or not addition.keys() <= ANNOTATIONS:
        raise ValueError("Unsupported annotation")
    result = dict(task)
    for key in ("deps", "unblocks"):
        refs = addition.get(key, [])
        if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
            raise ValueError("Expected prerequisite IDs")
        result[key] = task[key] + [ref for ref in refs if ref not in task[key]]
    if "urgent" in addition:
        if type(addition["urgent"]) is not bool or (task["urgent"] and not addition["urgent"]):
            raise ValueError("Invalid urgency inference")
        result["urgent"] = addition["urgent"]
    if "sev" in addition:
        result["sev"] = addition["sev"]
    if "resolution" in addition:
        resolution = addition["resolution"]
        if not (task["state"] in STOP_STATES and isinstance(resolution, dict)
                and set(resolution) == {"line", "reference"} and type(resolution["line"]) is int
                and resolution["line"] == task["locations"]["log"]
                and isinstance(resolution["reference"], str) and resolution["reference"].strip()):
            raise ValueError("A direct stop requires an answer for its last row")
        result["state"] = "pending"
    if "stop" in addition:
        if addition["stop"] not in STOP_STATES or result["state"] in ("invalid", "done"):
            raise ValueError("Invalid direct stop")
        result["state"] = addition["stop"]
    return result


def _matches_row(task: dict, entry: dict, rows: dict) -> bool:
    row = rows.get(task["id"])
    if not row or task["state"] != "done" or row["state"] != "done":
        return False
    candidates = {repo: sha for repo, sha in entry["acceptance"]["candidates"].items() if sha}
    commit = row["cells"][4]
    if not candidates:
        return commit in ("-", "—")
    if len(candidates) == 1 and commit == next(iter(candidates.values())):
        return True
    actual = [item.strip() for item in commit.split(";")]
    return sorted(actual) == sorted(f"{repo}@{sha}" for repo, sha in candidates.items())


def _state(task: dict, run: dict, rows: dict) -> str:
    name = task["id"]
    current = run["tasks"].get(name)
    if task["state"] == "invalid":
        return "invalid"
    if current and current.get("parked"):
        return "invalid" if task["state"] == "done" else "parked: needs-user"
    if not _go_allows(run, name):
        return "unapproved"
    if not current:
        return "invalid" if task["state"] == "done" else task["state"]
    if current["needs_revalidation"]:
        return "invalid"
    if not _bookkept(current):
        return "running"
    return "done" if _matches_row(task, current, rows) else "invalid"


def _commits(run: dict) -> dict[str, set[str]]:
    commits = {key: set() for key in run["bases"]}
    if run["close"]:
        for key, sha in run["close"]["candidates"].items():
            commits[key].add(sha)
    for task in run["tasks"].values():
        if task["acceptance"] and not task["needs_revalidation"]:
            for key, sha in task["acceptance"]["candidates"].items():
                if sha:
                    commits[key].add(sha)
    return commits


def _base_matches(parsed: dict, bases: dict) -> bool:
    if not parsed["log"] or not bases:
        return True
    declared = parsed["base"]
    if not declared:
        return False
    expected = {key: f"{base['branch']}@{base['sha']}" for key, base in bases.items()}
    if len(expected) == 1 and declared == next(iter(expected.values())):
        return True
    return sorted(item.strip() for item in declared.split(";")) == sorted(
        f"{key} {value}" for key, value in expected.items()
    )


def _frontier(parsed: dict, run: dict, additions: dict) -> dict:
    rows = {row["id"]: row for row in parsed["log"]}
    normalized = []
    issues = list(parsed["issues"])
    for task in parsed["tasks"]:
        annotated = _annotate(task, additions.get(task["id"], {}))
        state = _state(annotated, run, rows)
        if state == "invalid" and task["state"] != "invalid":
            issues.append({"code": "reconcile-acceptance", "id": task["id"]})
        normalized.append({**annotated, "state": state})
    result = schedule(normalized)
    return {**result, "issues": issues + result["issues"]}


def resume(request: dict) -> dict:
    """A view never changes a journal, grants approval or retries an interrupted action."""
    if not isinstance(request, dict) or not request.keys() <= INPUT:
        raise ValueError("Unknown resume field")
    owner = request.get("owner")
    if not isinstance(owner, str) or not owner.strip():
        raise ValueError("Missing caller identity")
    parsed = scan(request.get("text"))
    additions = request.get("annotations", {})
    ids = {task["id"] for task in parsed["tasks"]}
    if not isinstance(additions, dict) or not additions.keys() <= ids:
        raise ValueError("Unknown task in annotations")
    identity = {k: request[k] for k in ("root", "plan", "state_dir") if k in request}
    snapshot = journal({"op": "read", **identity})
    if not snapshot["ok"]:
        return _status(snapshot["error"])
    run = snapshot["state"]
    if run is None:
        return _status("initialize", revision=parsed["revision"])
    info = {"run_id": run["run_id"], "version": run["version"], "recovery": snapshot["recovery"]}
    if run["revision"] != parsed["revision"] or (
        run["plan_tasks"] is not None and set(run["plan_tasks"]) != ids
    ):
        return _status("revision-changed", **info)
    if run["phase"] == "closed":
        return _status("closed", **info)
    if run["owner"] != owner:
        return _status("claim" if run["owner"] is None else "owner-conflict", **info)
    if run["phase"] in ("awaiting_go", "declined") and not any(_go_allows(run, task) for task in ids):
        return _status(run["phase"], **info)
    if not _base_matches(parsed, run["bases"]):
        return _status("base-mismatch", **info)
    history_error = check_history(run["bases"], run["branches"], _commits(run))
    if history_error:
        return _status(history_error, **info)
    result = _frontier(parsed, run, additions)
    if run["phase"] == "close_pending":
        unresolved = ids - run["tasks"].keys()
        if unresolved or result["viable"] or any(
            reason not in STOP_STATES for reason in result["blocked"].values()
        ):
            return _status("reconcile-acceptance", **info, issues=result["issues"])
        return _status("close-pending", **info)
    return {"ok": True, "status": "active", **result, **info}
