"""Durable local coordinator for one FIWB project and logical plan."""

from hashlib import sha256
from pathlib import Path, PurePosixPath
import posixpath
import uuid

from . import journal_effects as effects
from .journal_effects import choice, identifiers, require, sha, text
from .journal_store import JournalError, list_records, locked, open_state, read_record, state_path, write_record


_SCHEMA = 1
_BOOKKEEPING = ("checkbox", "row", "commit")
_COMMON = {"op", "root", "plan", "state_dir"}
_REPO_FIELDS = {"branch", "sha", "worktree"}


def _keys(request):
    root = Path(text(request.get("root"), 4096))
    require(root.is_absolute())
    canonical_root = str(root.resolve())
    prefix = sha256(canonical_root.encode()).hexdigest() + "-"
    if request["op"] == "discover":
        return canonical_root, None, prefix
    plan = posixpath.normpath(text(request.get("plan"), 4096))
    require(not PurePosixPath(plan).is_absolute() and plan not in (".", "..") and not plan.startswith("../"))
    require("\\" not in plan)
    return canonical_root, plan, prefix + sha256(plan.encode()).hexdigest()


def _bases(value):
    require(isinstance(value, dict))
    result = {}
    for repo, base in value.items():
        effects.exact_object(base, _REPO_FIELDS)
        result[text(repo)] = {"branch": text(base["branch"]), "sha": sha(base["sha"]),
                              "worktree": _worktree(base["worktree"])}
    return result


def _worktree(value):
    worktree = Path(text(value, 4096))
    require(worktree.is_absolute())
    return str(worktree.resolve())


def _task_ids(request):
    if "tasks" not in request:
        return None
    result = identifiers(request["tasks"])
    require("close" not in result)
    return result


def _initialize(root, plan, owner, request):
    return {
        "schema": _SCHEMA, "root": root, "plan": plan, "run_id": uuid.uuid4().hex,
        "owner": owner, "revision": text(request.get("revision")), "scope": text(request.get("scope")),
        "version": 0, "phase": "awaiting_go", "approval": "pending", "approval_reference": None,
        "pending_tasks": None, "plan_tasks": _task_ids(request), "bases": _bases(request.get("bases")),
        "branches": {}, "tasks": {}, "effects": [], "close": None, "history": [], "past_runs": [],
    }


def _new_run(state, request):
    declined_local = state["phase"] == "close_pending" and state["approval"] == "declined" and state["close"] is None
    require(state["phase"] in ("closed", "declined") or declined_local, "run_not_reconciled")
    require(text(request.get("scope")) != state["scope"], "scope_unchanged")
    require(not _pending_effects(state), "run_not_reconciled")
    require(all(item["stage"] == "observed" for item in state["branches"].values()), "run_not_reconciled")
    require(all(_task_resolved(task) for task in state["tasks"].values()),
            "run_not_reconciled")
    replacement = _initialize(state["root"], state["plan"], state["owner"], request)
    archive = {key: value for key, value in state.items() if key != "past_runs"}
    replacement["past_runs"] = [*state["past_runs"], archive]
    replacement["version"] = state["version"]
    state.clear()
    state.update(replacement)


def _checked_record(record, root, plan=None):
    if record is None:
        return None
    require(isinstance(record, dict), "corrupt_state")
    require(type(record.get("schema")) is int and record["schema"] == _SCHEMA, "corrupt_state")
    require(record.get("root") == root and (plan is None or record.get("plan") == plan), "corrupt_state")
    require(type(record.get("version")) is int and record["version"] > 0, "corrupt_state")
    for field, expected in (("tasks", dict), ("effects", list), ("branches", dict), ("bases", dict),
                            ("history", list), ("past_runs", list), ("phase", str), ("run_id", str)):
        require(isinstance(record.get(field), expected), "corrupt_state")
    return record


def _answer_go(state, request):
    answer = choice(request.get("decision"), "authorized", "declined")
    reference = text(request.get("reference"))
    reopen = request.get("reopen", False)
    require(type(reopen) is bool)
    if state["approval"] == "declined" and answer == "authorized":
        require(reopen, "reopen_required")
    if state["approval"] == "authorized" and answer == "declined":
        state["pending_tasks"] = None
    state["history"].append({"revision": state["revision"], "scope": state["scope"],
                             "approval": answer, "reference": reference})
    state["approval"] = answer
    state["approval_reference"] = reference
    if answer == "authorized":
        state["pending_tasks"] = []


def _go_allows(state, task=None):
    if state["approval"] == "authorized":
        return True
    pending = state["pending_tasks"]
    known = state["plan_tasks"] or list(state["tasks"])
    return task in known and pending is not None and task not in pending


def _in_scope(state, task):
    return task != "close" and (state["plan_tasks"] is None or task in state["plan_tasks"])


def _revise(state, request):
    revision = text(request.get("revision"))
    reference = text(request.get("reference"))
    scope = text(request.get("scope"))
    require(revision != state["revision"], "revision_unchanged")
    previous = state["plan_tasks"]
    planned = _task_ids(request) if "tasks" in request else previous
    known = set(previous or ()) | set(planned or ()) | set(state["tasks"])
    affected = set(identifiers(request.get("affected")))
    require("close" not in affected and (planned is None or affected <= known))
    affected.update(set(previous or ()) ^ set(planned or ()))
    if scope != state["scope"]:
        affected.update(known)
        state["pending_tasks"] = None
        state["approval"] = "pending"
    elif affected:
        if state["pending_tasks"] is not None:
            state["pending_tasks"] = sorted(set(state["pending_tasks"]) | affected)
        state["approval"] = "pending"
    state["history"].append({"revision": state["revision"], "scope": state["scope"], "affected": sorted(affected),
                             "previous_approval": state["approval_reference"], "reference": reference})
    state.update(revision=revision, scope=scope, plan_tasks=planned)
    if affected or state["approval"] == "pending":
        state["approval_reference"] = None
    for task in affected & state["tasks"].keys():
        state["tasks"][task]["needs_revalidation"] = True
    if state["close"] is not None:
        state["history"].append({"previous_close": state["close"]})
        state["close"] = None
    effects.invalidate(state["effects"], affected | {"close"})


def _branch(state, request):
    repo = text(request.get("repo"))
    require(repo in state["bases"], "unknown_repo")
    name = text(request.get("branch"))
    reference = text(request.get("reference"))
    stage = choice(request.get("stage"), "intent", "observed")
    existing = state["branches"].get(repo)
    bound_task = existing.get("task") if existing is not None else None
    task = text(request["task"]) if "task" in request else bound_task
    default_worktree = existing["worktree"] if existing is not None else state["bases"][repo]["worktree"]
    worktree = _worktree(request.get("worktree", default_worktree))
    if stage == "intent":
        require(task is None or _in_scope(state, task), "unknown_task")
        require(_go_allows(state, task), "go_required")
        require(task is None or not state["tasks"].get(task, {}).get("parked"), "task_parked")
        require(state["close"] is None, "close_in_progress")
        require(existing is None, "branch_intent_exists")
        state["branches"][repo] = {"branch": name, "worktree": worktree, "stage": stage, "intent": reference}
        if task is not None:
            state["branches"][repo]["task"] = task
    else:
        require(existing is not None and bound_task == task and existing["branch"] == name and existing["worktree"] == worktree,
                "branch_mismatch")
        existing.update(stage=stage, observation=reference)


def _task(state, request):
    name = text(request.get("task"))
    task = state["tasks"].get(name)
    require(task is not None, "unknown_task")
    return name, task


def _start(state, request):
    name = text(request.get("task"))
    require(name != "close")
    require(_go_allows(state, name), "go_required")
    require(name not in state["tasks"], "task_exists")
    require(state["close"] is None, "close_in_progress")
    require(_in_scope(state, name), "unknown_task")
    repos = identifiers(request.get("repos"))
    require(set(repos) <= state["bases"].keys(), "unknown_repo")
    require(all(state["branches"].get(repo, {}).get("stage") != "intent" for repo in repos), "branch_unreconciled")
    blocked = [entry for entry in state["effects"] if entry["effect"]["task"] == name and entry["result"] == "unknown"]
    require(not blocked, "effect_reconciliation_required")
    state["tasks"][name] = _new_task(state["revision"], repos, effects.requirements(request.get("effects", []), repos))


def _new_task(revision, repos, required):
    return {"revision": revision, "repos": repos, "candidates": {}, "effects": required, "acceptance": None,
            "bookkeeping": {}, "needs_revalidation": False, "parked": None}


def _park(state, request):
    name = text(request.get("task"))
    reason = choice(request.get("reason"), "declined")
    reference = text(request.get("reference"))
    require(_in_scope(state, name), "unknown_task")
    task = state["tasks"].get(name)
    before_start = task is None
    if task is None:
        task = _new_task(state["revision"], [], [])
        state["tasks"][name] = task
    require(task["acceptance"] is None or task["needs_revalidation"], "task_already_accepted")
    require(task["parked"] is None, "task_already_parked")
    require(not _pending_effects(state, name), "effect_reconciliation_required")
    if task["needs_revalidation"]:
        state["history"].append({"task": name, "previous_task": dict(task), "reference": reference})
    task.update(parked={"reason": reason, "reference": reference, "before_start": before_start},
                acceptance=None, bookkeeping={}, needs_revalidation=False)
    effects.invalidate(state["effects"], {name})


def _reopen(state, request):
    name, task = _task(state, request)
    reference = text(request.get("reference"))
    require(_in_scope(state, name), "task_out_of_scope")
    require(_go_allows(state, name), "go_required")
    require(task["parked"] is not None, "task_not_parked")
    state["history"].append({"task": name, "previous_park": task["parked"], "reopened": reference})
    if task["parked"]["before_start"]:
        del state["tasks"][name]
    else:
        task["parked"] = None
    if state["close"] is not None:
        state["history"].append({"previous_close": state["close"]})
        state["close"] = None
        effects.invalidate(state["effects"], {"close"})


def _candidate(state, request):
    name, task = _task(state, request)
    repo = text(request.get("repo"))
    require(repo in task["repos"], "unknown_repo")
    previous = task["candidates"].get(repo)
    require(task["acceptance"] is None and task["parked"] is None
            and (not task["needs_revalidation"] or previous is None), "candidate_locked")
    expected_tree = state["branches"].get(repo, state["bases"][repo])["worktree"]
    require(_worktree(request.get("worktree", expected_tree)) == expected_tree, "worktree_mismatch")
    value = request.get("sha")
    require("sha" in request)
    if value is not None:
        sha(value)
    reference = text(request.get("reference"))
    if previous is not None and previous["sha"] != value:
        require("supersedes" in request and request["supersedes"] == previous["sha"], "candidate_mismatch")
        require(not _pending_effects(state, name, repo=repo, candidate=previous["sha"]), "effect_reconciliation_required")
        state["history"].append({"task": name, "repo": repo, "previous_candidate": previous})
        effects.invalidate(state["effects"], {name}, repo=repo)
    task["candidates"][repo] = {"sha": value, "worktree": expected_tree, "reference": reference}


def _candidate_map(value, repos):
    require(isinstance(value, dict))
    result = {text(repo): sha(candidate) if candidate is not None else None for repo, candidate in value.items()}
    require(result.keys() <= set(repos), "unknown_repo")
    return result


def _observed_candidates(task):
    return {repo: item["sha"] for repo, item in task["candidates"].items()}


def _revalidate(state, request):
    name, task = _task(state, request)
    require(task["needs_revalidation"], "revalidation_not_required")
    reference = text(request.get("reference"))
    observed = _candidate_map(request.get("candidates"), task["repos"])
    require(observed == _observed_candidates(task), "candidate_mismatch")
    outcome = choice(request.get("outcome"), "reuse", "replace", "retire")
    if outcome == "reuse":
        require(_in_scope(state, name), "task_out_of_scope")
        require(_go_allows(state, name), "go_required")
    if outcome in ("replace", "retire"):
        require(not _pending_effects(state, name), "effect_reconciliation_required")
    if outcome == "replace":
        require(_in_scope(state, name), "task_out_of_scope")
        require(task["parked"] is None, "task_parked")
    if outcome == "retire":
        require(state["plan_tasks"] is not None and name not in state["plan_tasks"], "task_in_scope")
    state["history"].append({"task": name, "previous_task": dict(task), "revalidation": outcome,
                             "reference": reference})
    if outcome in ("replace", "retire"):
        del state["tasks"][name]
    else:
        task.update(revision=state["revision"], acceptance=None, bookkeeping={}, needs_revalidation=False)


def _accept(state, request):
    name, task = _task(state, request)
    require(_in_scope(state, name), "task_out_of_scope")
    require(_go_allows(state, name), "go_required")
    require(not task["needs_revalidation"], "revalidation_required")
    require(task["acceptance"] is None, "task_already_accepted")
    require(task["parked"] is None, "task_parked")
    require(all(item["acceptance"] is None or _bookkept(item) for item in state["tasks"].values()),
            "bookkeeping_pending")
    reference = text(request.get("reference"))
    candidates = _candidate_map(request.get("candidates"), task["repos"])
    require(candidates.keys() == set(task["repos"]), "candidates_incomplete")
    require(candidates == _observed_candidates(task), "candidate_mismatch")
    require(effects.verified(state["effects"], name, task["effects"], candidates), "verification_required")
    require(all(entry["result"] != "unknown" for entry in state["effects"] if entry["effect"]["task"] == name),
            "effect_reconciliation_required")
    task["acceptance"] = {"reference": reference, "candidates": candidates, "revision": state["revision"]}


def _bookkept(task):
    return task["acceptance"] is not None and all(stage in task["bookkeeping"] for stage in _BOOKKEEPING)


def _task_resolved(task):
    return not task["needs_revalidation"] and (task["parked"] is not None or _bookkept(task))


def _bookkeeping(state, request):
    _, task = _task(state, request)
    require(task["acceptance"] is not None and not task["needs_revalidation"], "acceptance_required")
    reference = text(request.get("reference"))
    stage = choice(request.get("stage"), *_BOOKKEEPING)
    recorded = task["bookkeeping"]
    if stage in recorded:
        require(recorded[stage] == reference, "bookkeeping_already_recorded")
    else:
        require(stage == _BOOKKEEPING[len(recorded)], "bookkeeping_order")
        recorded[stage] = reference


def _all_bookkept(state):
    planned = state["plan_tasks"]
    tasks = state["tasks"]
    if planned is not None and set(planned) != tasks.keys():
        return False
    return all(_task_resolved(task) for task in tasks.values())


def _close_candidates(state, request):
    candidates = _candidate_map(request.get("candidates"), state["bases"])
    require(all(candidate is not None for candidate in candidates.values()))
    required = {repo for task in state["tasks"].values() if task["acceptance"] is not None
                for repo, candidate in task["acceptance"]["candidates"].items() if candidate is not None}
    require(required <= candidates.keys(), "candidates_incomplete")
    return candidates


def _close(state, request):
    stage = choice(request.get("stage"), "prepare", "review", "complete")
    current = state["close"]
    active_effects = request.get("effects", []) if stage == "prepare" else (current or {}).get("effects", [])
    require(_go_allows(state) or (state["approval"] == "declined" and not active_effects), "go_required")
    require(_all_bookkept(state), "bookkeeping_incomplete")
    require(all(branch["stage"] == "observed" for branch in state["branches"].values()), "branch_unreconciled")
    reference = text(request.get("reference"))
    candidates = _close_candidates(state, request)
    if stage == "prepare":
        require(not _pending_effects(state), "effect_reconciliation_required")
        if current is not None:
            state["history"].append({"previous_close": current})
            effects.invalidate(state["effects"], {"close"})
        state["close"] = {"stage": stage, "candidates": candidates, "prepare": reference,
                          "effects": effects.requirements(request.get("effects", []), candidates)}
        return
    require("effects" not in request)
    require(current is not None and candidates == current["candidates"], "candidate_mismatch")
    if stage == "review":
        require(current["stage"] == "prepare", "close_order")
    else:
        require(current["stage"] == "review", "close_order")
        require(not _pending_effects(state), "effect_reconciliation_required")
        require(effects.verified(state["effects"], "close", current["effects"], candidates), "verification_required")
    current.update({"stage": stage, stage: reference})


def _current_effect(state, key):
    name, repo = key["task"], key["repo"]
    require(_go_allows(state, None if name == "close" else name), "go_required")
    if name == "close":
        close = state["close"]
        require(close is not None and close["stage"] == "review", "close_review_required")
        candidates, required = close["candidates"], close["effects"]
    else:
        task = state["tasks"].get(name)
        require(task is not None, "unknown_task")
        require(_in_scope(state, name), "task_out_of_scope")
        require(task["acceptance"] is None and task["parked"] is None and not task["needs_revalidation"],
                "candidate_locked")
        candidates, required = _observed_candidates(task), task["effects"]
    descriptor = {field: key[field] for field in ("repo", "action", "target")}
    require(descriptor in required, "effect_not_declared")
    require(candidates.get(repo) == key["candidate"], "candidate_mismatch")


def _effect(state, request):
    op = request["op"]
    key = effects.identity(request.get("effect"))
    if op in ("decision", "intent"):
        _current_effect(state, key)
    else:
        task = state["tasks"].get(key["task"])
        if task is not None and _selected_effect(state, key):
            require(task["acceptance"] is None or task["needs_revalidation"], "acceptance_locked")
    handlers = {"decision": effects.decide, "intent": effects.intend, "reconcile": effects.reconcile,
                "evidence": effects.evidence}
    handlers[op](state["effects"], key, request)


def _pending_effects(state, task=None, repo=None, candidate=None):
    return any(effects.unsettled(entry) for entry in state["effects"]
               if (task is None or entry["effect"]["task"] == task)
               and (repo is None or entry["effect"]["repo"] == repo)
               and (candidate is None or entry["effect"]["candidate"] == candidate))


def _phase(state):
    if state["close"] is not None and state["close"]["stage"] == "complete":
        return "closed"
    if state["close"] is not None:
        return "close_pending"
    if state["approval"] == "pending":
        return "awaiting_go"
    if state["plan_tasks"] is not None and _all_bookkept(state) and (state["approval"] == "authorized" or state["tasks"]):
        return "close_pending"
    if state["approval"] == "declined" and not any(_go_allows(state, name) for name in state["plan_tasks"] or state["tasks"]):
        return "declined"
    return "active"


def _task_recovery(name, task):
    if task["needs_revalidation"]:
        return [{"step": "revalidate_task", "task": name}]
    if task["parked"] is not None:
        return []
    if task["acceptance"] is None:
        missing = [repo for repo in task["repos"] if repo not in task["candidates"]]
        return ([{"step": "observe_task", "task": name, "repo": repo} for repo in missing]
                if missing else [{"step": "check_acceptance", "task": name}])
    for stage in _BOOKKEEPING:
        if stage not in task["bookkeeping"]:
            return [{"step": "reconcile_bookkeeping", "task": name, "stage": stage}]
    return []


def _selected_effect(state, key):
    task = key["task"]
    repo = key["repo"]
    current = state["close"] if task == "close" else state["tasks"].get(task)
    if current is None or current.get("parked") is not None:
        return False
    candidates = current["candidates"] if task == "close" else _observed_candidates(current)
    descriptor = {field: key[field] for field in ("repo", "action", "target")}
    return descriptor in current["effects"] and candidates.get(repo) == key["candidate"]


def _recovery(state):
    if state is None or state["phase"] == "closed":
        return []
    result = []
    for entry in state["effects"]:
        if entry["result"] == "unknown":
            operation = entry["attempts"][-1]["operation_id"] if entry["attempts"] else None
            result.append({"step": "reconcile_effect", "effect": entry["effect"], "operation_id": operation})
        elif (entry["result"] == "applied" and entry["verification"] != "verified"
              and (effects.unsettled(entry) or _selected_effect(state, entry["effect"]))):
            result.append({"step": "verify_effect", "effect": entry["effect"]})
    result.extend({"step": "observe_branch", "repo": repo, "branch": branch["branch"], "worktree": branch["worktree"]}
                  for repo, branch in state["branches"].items() if branch["stage"] == "intent")
    for name, task in state["tasks"].items():
        result.extend(_task_recovery(name, task))
    if state["phase"] == "awaiting_go":
        result.append({"step": "await_go"})
    if state["phase"] == "close_pending":
        close = state["close"]
        next_close = {"prepare": "review", "review": "complete"}
        result.append({"step": "resume_close", "stage": next_close[close["stage"]] if close else "prepare"})
    return result


def _find_all(directory, root, prefix):
    if directory is None:
        return []
    result = []
    for name in sorted(list_records(directory)):
        if not name.startswith(prefix) or not name.endswith(".json"):
            continue
        state = _checked_record(read_record(directory, name), root)
        if state is None:
            continue
        if state["phase"] != "closed" and (state["phase"] != "declined" or _recovery(state)):
            result.append(state)
    return result


_HANDLERS = {
    "go": _answer_go, "revise": _revise, "branch": _branch, "start": _start, "park": _park,
    "reopen": _reopen,
    "candidate": _candidate, "revalidate": _revalidate, "accept": _accept, "bookkeeping": _bookkeeping,
    "close": _close, "decision": _effect, "intent": _effect, "reconcile": _effect, "evidence": _effect,
    "new_run": _new_run,
}
_INIT = {"revision", "scope", "tasks", "bases"}
_EFFECT = {"effect"}
_OBSERVATION = {"observed_candidate", "observed_target", "reference"}
_FIELDS = {
    "read": set(), "discover": set(), "init": _INIT, "new_run": _INIT,
    "claim": set(), "release": set(), "recover": {"previous_owner", "inactive_ref", "observation_ref"},
    "go": {"decision", "reference", "reopen"}, "revise": {"revision", "scope", "affected", "reference", "tasks"},
    "branch": {"repo", "branch", "stage", "reference", "worktree", "task"}, "start": {"task", "repos", "effects"},
    "park": {"task", "reason", "reference"}, "reopen": {"task", "reference"},
    "candidate": {"task", "repo", "sha", "reference", "supersedes", "worktree"},
    "decision": _EFFECT | {"decision", "reference", "reopen"},
    "intent": _EFFECT | {"operation_id", "reference"},
    "reconcile": _EFFECT | _OBSERVATION | {"result", "operation_id", "authoritative"},
    "evidence": _EFFECT | _OBSERVATION | {"status", "http_status"},
    "revalidate": {"task", "outcome", "candidates", "reference"},
    "accept": {"task", "candidates", "reference"}, "bookkeeping": {"task", "stage", "reference"},
    "close": {"stage", "candidates", "reference", "effects"},
}


def _transfer(state, request, owner):
    op = request["op"]
    current = state["owner"]
    if op == "recover":
        previous = text(request.get("previous_owner"))
        inactivity = text(request.get("inactive_ref"))
        observation = text(request.get("observation_ref"))
        require(previous == current and previous != owner, "owner_conflict")
        state["history"].append({"previous_owner": previous, "inactive_ref": inactivity,
                                 "observation_ref": observation})
    else:
        require(current in (None, owner), "owner_conflict")
    state["owner"] = owner


def _apply(state, root, plan, request, owner):
    op = request["op"]
    if state is None:
        require(op == "init", "journal_missing")
        require(request["version"] == 0, "version_conflict")
        return _initialize(root, plan, owner, request)
    require(state["version"] == request["version"], "version_conflict")
    require(op != "init", "journal_exists")
    if op in ("claim", "recover"):
        _transfer(state, request, owner)
        return state
    require(state["owner"] == owner, "owner_conflict")
    if op == "release":
        state["owner"] = None
        return state
    reopen_go = op == "go" and state["approval"] == "declined" and request.get("decision") == "authorized"
    require(state["phase"] != "closed" or op in ("new_run", "reopen") or reopen_go, "run_closed")
    _HANDLERS[op](state, request)
    return state


def _journal(request):
    require(isinstance(request, dict))
    op = choice(request.get("op"), *_FIELDS)
    read_only = op in ("read", "discover")
    allowed = _COMMON if read_only else _COMMON | {"owner", "version"}
    require(request.keys() <= allowed | _FIELDS[op])
    require(op != "discover" or "plan" not in request)
    root, plan, name = _keys(request)
    require("state_dir" not in request or request["state_dir"] is not None)
    path = state_path(request.get("state_dir"))
    if not read_only:
        owner = text(request.get("owner"))
        require(type(request.get("version")) is int and request["version"] >= 0)
    with open_state(path, create=not read_only) as directory:
        if op == "discover":
            return {"ok": True, "states": _find_all(directory, root, name)}
        filename = name + ".json"
        if op == "read":
            state = _checked_record(read_record(directory, filename), root, plan) if directory is not None else None
        else:
            with locked(directory, name + ".lock"):
                previous = _checked_record(read_record(directory, filename), root, plan)
                state = _apply(previous, root, plan, request, owner)
                state["version"] += 1
                state["phase"] = _phase(state)
                write_record(directory, filename, state)
    return {"ok": True, "state": state, "recovery": _recovery(state)}


def journal(request: dict) -> dict:
    """Read or transition a FIWB journal; recorded intent calls no tools or destinations."""
    try:
        return _journal(request)
    except JournalError as error:
        return {"ok": False, "error": str(error)}
    except (OSError, RuntimeError):
        return {"ok": False, "error": "storage_error"}
    except (KeyError, TypeError, IndexError, AttributeError):
        return {"ok": False, "error": "corrupt_state"}
