"""Resolve concrete host capabilities and batch routing without dispatching a worker."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

ROLES = ("implementation", "judgment", "trivial")
JUDGMENT = frozenset({
    "judgment", "authz", "authentication", "authorization", "security", "architecture",
    "contract", "debugging", "integration", "final-review", "design", "escalation",
})
HOSTS = ("claude", "codex", "organizer")
KIND = JUDGMENT | {"implementation", "trivial", "review", "docs"}
UDS = {"assigned", "compatible", "quota", "taken", "go"}
FLAGS = UDS | {"session_only", "pipeline", "durable", "tests", "workflow_prepared",
               "main_judgment", "reviewer_available"}
FIELDS = FLAGS | {"host", "tools", "models", "kind", "units", "viable", "files", "batch", "workflow_fields"}
SLUG = re.compile(r"gpt-([0-9]{1,6}(?:\.[0-9]{1,6})*)-(astra|sol|terra)")


@lru_cache(maxsize=1)
def contract() -> dict:
    """The marked block is the single role catalog for code and human readers."""
    text = (Path(__file__).resolve().parents[2] / "SKILL.md").read_text(encoding="utf-8")
    start = "<!-- fiwb-runtime-contract:start -->"
    end = "<!-- fiwb-runtime-contract:end -->"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("Expected one FIWB runtime contract")
    section = text.partition(start)[2].partition(end)[0].strip().splitlines()
    fence = chr(96) * 3
    if len(section) < 3 or section[0] != fence + "json" or section[-1] != fence:
        raise ValueError("Invalid FIWB runtime contract")
    rules = json.loads("\n".join(section[1:-1]))
    if not isinstance(rules, dict) or rules.get("schema") != 2:
        raise ValueError("Unsupported FIWB runtime contract")
    _check_catalog(rules)
    return rules


def _check_catalog(rules: dict) -> None:
    models, tools = rules.get("models"), rules.get("tools")
    if not isinstance(models, dict) or not isinstance(tools, dict) or models.get("effort") != "xhigh":
        raise ValueError("Invalid adapter contract")
    for host in ("claude", "codex"):
        spec, slots = tools.get(host), models.get(host)
        if not isinstance(spec, dict) or not isinstance(spec.get("agent"), str):
            raise ValueError("Invalid adapter tool")
        if not isinstance(slots, dict) or set(slots) != set(ROLES):
            raise ValueError("Invalid model roles")
    for item in models["codex"].values():
        if not isinstance(item, dict) or item.get("family") not in ("sol", "astra", "terra"):
            raise ValueError("Invalid model family")
        floor = item.get("minimum")
        if not isinstance(floor, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6})*", floor):
            raise ValueError("Invalid model floor")
    if not all(isinstance(name, str) and name for name in models["claude"].values()):
        raise ValueError("Invalid Claude alias")


def _names(items: object) -> set[str]:
    if not isinstance(items, list) or not all(isinstance(s, str) and s for s in items):
        raise ValueError("Expected a list of capability names")
    return set(items)


def _catalog(entries: object, effort: str) -> set[str]:
    if not isinstance(entries, list):
        raise ValueError("Expected a model catalog")
    names = set()
    for item in entries:
        if isinstance(item, str) and item:
            names.add(item)  # Bare names have already been filtered by the host.
        elif (isinstance(item, dict) and isinstance(item.get("slug"), str)
              and item["slug"] and set(item) == {"slug", "efforts"}):
            if effort in _names(item["efforts"]):
                names.add(item["slug"])
        else:
            raise ValueError("Expected a model name or slug and efforts")
    return names


def _version(value: str) -> tuple[int, ...]:
    return tuple(map(int, value.split(".")))


def _resolve(host: str, catalog: set[str], model_rules: dict) -> dict[str, str]:
    slots = model_rules[host]
    if host == "claude":
        return {role: slots[role] for role in ROLES if slots[role] in catalog}

    candidates = [(match[2], _version(match[1]), slug)
                  for slug in catalog if (match := SLUG.fullmatch(slug))]
    models = {}
    for role in ROLES:
        family = slots[role]["family"]
        floor = _version(slots[role]["minimum"])
        eligible = [(v, slug) for f, v, slug in candidates if f == family and v >= floor]
        if eligible:
            models[role] = max(eligible)[1]
    return models


def _validate(req: dict) -> None:
    if not isinstance(req, dict) or not req.keys() <= FIELDS or req.get("host") not in HOSTS:
        raise ValueError("Unknown routing field or host")
    if any(type(req[field]) is not bool for field in req.keys() & FLAGS):
        raise ValueError("Capability flags must be booleans")
    if req["host"] != "organizer" and UDS & req.keys():
        raise ValueError("A UDS assignment cannot use a native dispatch")
    for name in ("viable", "files", "units"):
        if name in req and (type(req[name]) is not int or req[name] < 0):
            raise ValueError("Invalid task or resource count")
    if req.get("viable", 1) < 1 or req.get("units", 0) > req.get("viable", 1):
        raise ValueError("Invalid ready group size")
    if req.get("batch") not in (None, "SDD", "INLINE", "WORKFLOW"):
        raise ValueError("Invalid batch mode")
    if not isinstance(req.get("kind", ""), str) or req.get("kind", "implementation") not in KIND:
        raise ValueError("Unknown kind of work")


def _mode(req: dict) -> str:
    if req.get("session_only"):
        return "INLINE"
    if req.get("batch"):
        return req["batch"]
    if req.get("units", 0) >= 6 or req.get("pipeline") or req.get("durable"):
        return "WORKFLOW"
    if req.get("viable", 1) <= 2 or (req.get("files", 3) <= 2 and not req.get("tests", True)):
        return "INLINE"
    return "SDD"


def _hold(reason: str, question: str) -> dict:
    return {"ok": False, "effective": "parked: needs-user", "reason": reason, "question": question}


def route(request: dict) -> dict:
    """Decide once per batch. Recheck ownership, capabilities and review before acceptance."""
    _validate(request)
    rules = contract()
    host = request["host"]
    tools = _names(request.get("tools", []))
    workflow_fields = _names(request.get("workflow_fields", []))
    effort = rules["models"]["effort"]
    catalog = _catalog(request.get("models", []), effort)
    question = "AskUserQuestion" if "AskUserQuestion" in tools else "plain-text"
    if host == "organizer":
        required = UDS | {"reviewer_available"}
        if all(request.get(key) is True for key in required):
            return {"ok": True, "selected": "UDS", "effective": "UDS", "question": "plain-text"}
        return _hold("organizer-not-ready", "plain-text")

    agent = rules["tools"][host]["agent"]
    models = _resolve(host, catalog, rules["models"])
    if agent not in tools or len(models) != len(ROLES):
        return _hold("incomplete-adapter", question)
    if not request.get("reviewer_available"):
        return _hold("reviewer-unavailable", question)
    selected = effective = _mode(request)
    workflow_ready = (host == "claude" and "Workflow" in tools and
                      {"model", "effort"} <= workflow_fields and request.get("workflow_prepared"))
    if selected == "WORKFLOW" and not workflow_ready:
        effective = "SDD"
    kind = request.get("kind", "implementation")
    role = "judgment" if kind in JUDGMENT else "trivial" if kind == "trivial" else "implementation"
    if role == "judgment" and effective == "INLINE" and not request.get("main_judgment"):
        if request.get("session_only"):
            return _hold("session-needs-judgment", question)
        effective = "SDD"
    reviewer = models["judgment" if role == "judgment" else "implementation"]
    return {"ok": True, "selected": selected, "effective": effective, "models": models,
            "question": question, "agent": agent, "effort": effort, "role": role,
            "implementer": "main" if effective == "INLINE" else models[role],
            "reviewer": reviewer, "final_reviewer": models["judgment"]}
