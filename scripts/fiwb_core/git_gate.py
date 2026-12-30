"""Inspect local Git data for a close decision. Never merge, push, deploy or contact a remote."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
ACTIONS = ("finish", "integrate", "publish", "deploy")
FIELDS = {
    "repo", "base", "branch", "candidate", "review", "verified", "pending_content", "action",
    "target", "tip", "approved_commits", "order", "cd", "deployment_target", "deployment_order",
}


class _Hold(Exception):
    """A release precondition is missing. No Git action has been performed."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise _Hold(reason)


def _git(repo: Path, *args: str, failure: str = "git-unavailable") -> str:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1")
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "-c", "core.fsmonitor=false", *args],
            env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise _Hold("git-unavailable") from exc
    _require(result.returncode == 0, failure)
    return os.fsdecode(result.stdout).rstrip("\r\n")


def _sha(value: object) -> bool:
    return isinstance(value, str) and OID.fullmatch(value) is not None


def _ancestor(repo: Path, sha: str, candidate: str, reason: str) -> None:
    _require(_sha(sha), reason)
    commit = _git(repo, "rev-parse", "--verify", sha + "^{commit}", failure=reason)
    _require(commit == sha, reason)
    _git(repo, "merge-base", "--is-ancestor", sha, candidate, failure="non-fast-forward")


def _worktree(req: dict) -> Path:
    name = req.get("repo")
    _require(isinstance(name, str) and Path(name).is_absolute(), "unknown-worktree")
    try:
        repo = Path(name).resolve(strict=True)
        top = _git(repo, "rev-parse", "--show-toplevel", failure="unknown-worktree")
        _require(Path(top).resolve(strict=True) == repo, "wrong-worktree")
    except (OSError, RuntimeError, ValueError) as exc:
        raise _Hold("unknown-worktree") from exc
    return repo


def _check_candidate(repo: Path, candidate: str, branch: str) -> None:
    actual = _git(repo, "symbolic-ref", "--quiet", "HEAD", failure="work-branch-changed")
    _require(_valid_target(branch) and actual == "refs/heads/" + branch, "work-branch-changed")
    _require(_sha(candidate) and _git(repo, "rev-parse", "HEAD") == candidate, "candidate-changed")
    _require(not _git(repo, "status", "--porcelain=v1", "--untracked-files=normal",
                      "--ignore-submodules=none"), "uncommitted-work")


def _valid_target(value: object) -> bool:
    return (isinstance(value, str) and bool(value.strip()) and value.strip() == value
            and not value.startswith("-") and value.isprintable())


def check_history(bases: dict, branches: dict, accepted: dict[str, set[str]]) -> str | None:
    """On resume verify the recorded branch and that every accepted commit is in its history."""
    try:
        for key, base in bases.items():
            recorded = branches.get(key, base)
            _require(recorded.get("stage", "observed") == "observed", "branch-unreconciled")
            repo = _worktree({"repo": recorded["worktree"]})
            branch = _git(repo, "symbolic-ref", "--quiet", "HEAD", failure="work-branch-changed")
            _require(branch == "refs/heads/" + recorded["branch"], "work-branch-changed")
            commits = sorted(accepted.get(key, set()) | {base["sha"]})
            _require(all(map(_sha, commits)), "unknown-commit")
            for offset in range(0, len(commits), 128):
                absent = _git(repo, "rev-list", "--max-count=1", *commits[offset:offset + 128],
                              "--not", "HEAD", failure="unknown-commit")
                _require(not absent, "accepted-commit-missing")
    except _Hold as error:
        return str(error)
    return None


def _target(req: dict, repo: Path, candidate: str) -> str:
    """For publication the controller must supply a freshly observed exact remote ref tip."""
    action = req["action"]
    if action == "finish":
        return req["base"]
    target = req.get("target")
    _require(_valid_target(target), "unknown-target")
    if action == "deploy":
        return req["base"]
    tip = req.get("tip")
    if action == "integrate":
        ref = "refs/heads/" + target
        _git(repo, "check-ref-format", ref, failure="unknown-target")
        current = _git(repo, "show-ref", "--verify", "--hash", ref, failure="unknown-target")
        _require(current == tip, "target-changed")
    else:
        _require("/" in target and not target.startswith("/"), "unknown-target")
        _git(repo, "check-ref-format", "refs/remotes/" + target, failure="unknown-target")
    _ancestor(repo, tip, candidate, "unknown-target")
    return tip


def _review(req: dict, start: str, candidate: str) -> None:
    review = req.get("review")
    _require(isinstance(review, dict)
             and review.get("base") == req["base"] and review.get("role") == "judgment"
             and review.get("independent") is True and review.get("verdict") == "yes"
             and review.get("blocking") == [] and review.get("from") == start
             and review.get("to") == candidate, "review-incomplete")


def _order(action: str, target: str, candidate: str) -> dict:
    return {"action": action, "target": target, "candidate": candidate}


def _authority(req: dict, outgoing: list[str], candidate: str) -> None:
    action = req["action"]
    if action == "finish":
        return
    _require(req.get("order") == _order(action, req["target"], candidate), "authorization-required")
    if action == "deploy":
        return
    owned = req.get("approved_commits")
    _require(isinstance(owned, list) and len(owned) == len(outgoing)
             and all(_sha(sha) for sha in owned) and set(owned) == set(outgoing), "unscoped-range")
    _require(req.get("cd") in ("no", "production"), "unknown-cd")
    if req["cd"] == "production":
        dest = req.get("deployment_target")
        _require(_valid_target(dest) and req.get("deployment_order") == _order("deploy", dest, candidate),
                 "deployment-authorization-required")


def check_close(request: dict) -> dict:
    """Return a preflight decision, never a receipt. External observations are caller inputs."""
    if not isinstance(request, dict) or not request.keys() <= FIELDS or request.get("action") not in ACTIONS:
        raise ValueError("Unknown close field or action")
    try:
        _require(request.get("pending_content") is False, "pending-content")
        _require(request.get("verified") is True, "unverified")
        repo = _worktree(request)
        candidate = request.get("candidate")
        _check_candidate(repo, candidate, request.get("branch"))
        _ancestor(repo, request.get("base"), candidate, "unknown-base")
        start = _target(request, repo, candidate)
        if request["action"] in ("publish", "integrate") and start == candidate:
            return {"ok": True, "executed": False, "status": "already-at-target", "outgoing": []}
        _review(request, start, candidate)
        outgoing = _git(repo, "rev-list", "--reverse", "--topo-order", start + ".." + candidate).splitlines()
        _authority(request, outgoing, candidate)
        _check_candidate(repo, candidate, request.get("branch"))
        if request["action"] == "integrate":
            _target(request, repo, candidate)
        status = "local-only" if request["action"] == "finish" else "ready"
        return {"ok": True, "status": status, "executed": False,
                "candidate": candidate, "from": start, "outgoing": outgoing}
    except _Hold as error:
        return {"ok": False, "executed": False, "status": "hold", "reason": str(error)}
