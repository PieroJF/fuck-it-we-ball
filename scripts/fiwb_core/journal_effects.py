"""Permission and observation transitions for effects recorded by the journal."""

import re

from .journal_store import JournalError


_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_EFFECT_FIELDS = ("task", "repo", "action", "target", "candidate")
_REQUIREMENT_FIELDS = ("repo", "action", "target")


def require(condition, error="invalid_request"):
    if not condition:
        raise JournalError(error)


def text(value, limit=200):
    require(isinstance(value, str) and 0 < len(value) <= limit and value.isprintable() and value == value.strip())
    return value


def choice(value, *choices):
    require(isinstance(value, str) and value in choices)
    return value


def sha(value):
    require(isinstance(value, str) and _SHA.fullmatch(value) is not None)
    return value


def identifiers(items):
    require(isinstance(items, list))
    result = [text(item) for item in items]
    require(len(result) == len(set(result)))
    return result


def exact_object(value, fields):
    require(isinstance(value, dict) and set(value) == set(fields))
    return value


def requirements(items, repos):
    require(isinstance(items, list))
    result = []
    for item in items:
        exact_object(item, _REQUIREMENT_FIELDS)
        entry = {key: text(item[key]) for key in _REQUIREMENT_FIELDS}
        require(entry["repo"] in repos and entry not in result)
        result.append(entry)
    return result


def identity(value):
    exact_object(value, _EFFECT_FIELDS)
    effect = {key: text(value[key]) for key in _EFFECT_FIELDS}
    sha(effect["candidate"])
    return effect


def matching(effects, effect):
    return next((entry for entry in effects if entry["effect"] == effect), None)


def observation(request, key):
    require(text(request.get("observed_target")) == key["target"], "target_mismatch")
    require(sha(request.get("observed_candidate")) == key["candidate"], "candidate_mismatch")
    return text(request.get("reference"))


def decide(effects, key, request):
    answer = choice(request.get("decision"), "authorized", "declined", "verify")
    reference = text(request.get("reference"))
    reopen = request.get("reopen", False)
    require(type(reopen) is bool)
    entry = matching(effects, key)
    if entry is None:
        entry = {"effect": key, "decision": "pending", "result": "none", "verification": "pending",
                 "attempts": [], "history": []}
        effects.append(entry)
    if entry["decision"] == "declined" and answer != "declined":
        require(reopen, "reopen_required")
    entry["decision"] = answer
    if answer == "verify" and entry["result"] == "none":
        entry["result"] = "unknown"
    entry["history"].append({"decision": answer, "reference": reference})


def intend(effects, key, request):
    entry = matching(effects, key)
    require(entry is not None and entry["decision"] == "authorized", "effect_not_authorized")
    require(entry["result"] in ("none", "not_applied"), "effect_reconciliation_required")
    operation = text(request.get("operation_id"))
    reference = text(request.get("reference"))
    require(all(attempt["operation_id"] != operation for item in effects for attempt in item["attempts"]),
            "duplicate_operation")
    entry["attempts"].append({"operation_id": operation, "reference": reference})
    entry["result"] = "unknown"
    entry["verification"] = "pending"


def reconcile(effects, key, request):
    entry = matching(effects, key)
    require(entry is not None and entry["result"] != "none", "effect_not_started")
    reference = observation(request, key)
    operation = request.get("operation_id")
    if operation is not None:
        text(operation)
    current = entry["attempts"][-1]["operation_id"] if entry["attempts"] else None
    require(operation == current, "operation_mismatch")
    result = choice(request.get("result"), "unknown", "not_applied", "applied")
    authoritative = request.get("authoritative", False)
    require(type(authoritative) is bool)
    if result == "not_applied":
        require(authoritative, "absence_unconfirmed")
    if entry["result"] == "applied":
        require(result != "not_applied", "effect_already_applied")
    else:
        entry["result"] = result
    observation_entry = {"result": result, "reference": reference, "operation_id": operation,
                         "authoritative": authoritative}
    entry["history"].append(observation_entry)
    if result == "applied":
        entry["receipt"] = observation_entry


def evidence(effects, key, request):
    entry = matching(effects, key)
    require(entry is not None and entry["result"] == "applied", "effect_not_applied")
    reference = observation(request, key)
    status = choice(request.get("status"), "verified", "failed", "inaccessible")
    code = request.get("http_status")
    require(code is None or (type(code) is int and 100 <= code <= 599))
    if key["action"] == "deploy" and status == "verified":
        require(code == 200, "verification_required")
    entry["verification"] = status
    entry["history"].append({"verification": status, "reference": reference, "http_status": code})


def verified(effects, task, required, candidates):
    for item in required:
        key = {**item, "task": task, "candidate": candidates.get(item["repo"])}
        entry = matching(effects, key)
        if entry is None or entry["verification"] != "verified":
            return False
    return True


def unsettled(entry):
    if entry["result"] == "unknown":
        return True
    if entry["result"] != "applied" or entry["verification"] == "verified":
        return False
    latest = next((item for item in reversed(entry["history"]) if "verification" in item and "reference" in item), {})
    return latest.get("verification") != "verified"


def invalidate(effects, tasks, repo=None, *, reason="scope_changed"):
    for entry in effects:
        key = entry["effect"]
        if key["task"] in tasks and (repo is None or key["repo"] == repo):
            entry["history"].append({"decision": entry["decision"], "verification": entry["verification"],
                                     "reason": reason})
            if entry["decision"] != "declined":
                entry["decision"] = "pending"
            entry["verification"] = "pending"
