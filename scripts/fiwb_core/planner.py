"""Compute the ready frontier from explicit task state and dependencies."""

import re
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field


ID = re.compile(r'(?:[A-Za-z][A-Za-z0-9]*|[0-9]+)')
SEVERITY = {'low': 0, 'med': 1, 'high': 2}
PARTIAL = 'partial: context-ceiling'
DERIVED = 'parked: blocked-by-parked'
STOP_STATES = frozenset({
    'parked: hard-stop', 'parked: needs-user', 'parked: fix-loop-exhausted',
    'parked: arch-deviation',
})
LOG_STATES = STOP_STATES | {'done', DERIVED, PARTIAL}
RUNTIME_STOPS = STOP_STATES | {'unapproved', 'running'}
VALID_STATES = LOG_STATES | RUNTIME_STOPS | {'pending', 'invalid'}


def state_name(value: object) -> str:
    """Normalize spacing in a state without accepting unknown vocabulary."""
    if not isinstance(value, str):
        return ''
    return re.sub(r'\s*:\s*', ': ', value.strip().casefold())


@dataclass
class Graph:
    tasks: dict = field(default_factory=dict)
    requires: dict = field(default_factory=dict)
    dependents: dict = field(default_factory=dict)
    invalid: set = field(default_factory=set)
    unidentified: set = field(default_factory=set)
    issues: list = field(default_factory=list)

    def reject(self, code: str, task_id: str, **fields: object) -> None:
        self.invalid.add(task_id)
        self.issues.append({'code': code, 'id': task_id, **fields})


def _read_tasks(graph: Graph, tasks: list[dict]) -> tuple[list[dict], list[tuple[int, dict]]]:
    definitions = []
    unidentified = []
    for index, raw_task in enumerate(tasks):
        task_id = raw_task.get('id') if isinstance(raw_task, dict) else None
        if not isinstance(task_id, str) or not ID.fullmatch(task_id):
            graph.issues.append({'code': 'missing-id', 'id': None, 'index': index})
            if isinstance(raw_task, dict):
                unidentified.append((index, raw_task))
            continue
        if raw_task.get('unattributed_prerequisites'):
            graph.unidentified.add(task_id)
            graph.issues.append({'code': 'unidentified-prerequisite', 'id': task_id, 'index': index})
        definitions.append(raw_task)
        if task_id in graph.tasks:
            graph.reject('duplicate-id', task_id, index=index)
            continue
        state = state_name(raw_task.get('state', 'pending'))
        urgent = raw_task.get('urgent', False)
        severity = raw_task.get('sev', 'med')
        if state not in VALID_STATES:
            graph.reject('invalid-state', task_id, index=index)
        if state == 'invalid':
            graph.invalid.add(task_id)
        if not isinstance(urgent, bool):
            graph.reject('invalid-urgent', task_id, index=index)
        if not isinstance(severity, str) or severity not in SEVERITY:
            graph.reject('invalid-severity', task_id, index=index)
        graph.tasks[task_id] = {'state': state, 'urgent': urgent, 'sev': severity}
        graph.requires[task_id] = set()
        graph.dependents[task_id] = set()
    return definitions, unidentified


def _references(graph: Graph, task: dict, name: str) -> Iterator[str]:
    task_id = task['id']
    references = task.get(name, [])
    if not isinstance(references, list):
        graph.reject('invalid-references', task_id, field=name)
        return
    known = set()
    for reference in references:
        if not isinstance(reference, str) or not ID.fullmatch(reference):
            graph.reject('invalid-reference', task_id, field=name)
        elif reference in known:
            graph.reject('duplicate-reference', task_id, field=name, reference=reference)
        elif reference == task_id:
            graph.reject('self-dependency', task_id, field=name, reference=reference)
        elif reference not in graph.tasks:
            graph.reject('missing-reference', task_id, field=name, reference=reference)
        else:
            yield reference
        if isinstance(reference, str):
            known.add(reference)


def _make_graph(tasks: list[dict]) -> Graph:
    graph = Graph()
    definitions, unidentified = _read_tasks(graph, tasks)
    for task in definitions:
        task_id = task['id']
        for prerequisite in _references(graph, task, 'deps'):
            graph.requires[task_id].add(prerequisite)
            graph.dependents[prerequisite].add(task_id)
        for dependent in _references(graph, task, 'unblocks'):
            graph.requires[dependent].add(task_id)
            graph.dependents[task_id].add(dependent)
    for index, task in unidentified:
        references = task.get('unblocks')
        if not isinstance(references, list):
            continue
        for target in dict.fromkeys(ref for ref in references if isinstance(ref, str) and ref in graph.tasks):
            graph.unidentified.add(target)
            graph.issues.append({'code': 'unidentified-prerequisite', 'id': target, 'index': index})
    return graph


def _finish_order(adjacency: dict) -> list[str]:
    order = []
    visited = set()
    for node in adjacency:
        if node in visited:
            continue
        visited.add(node)
        stack = [(node, iter(adjacency[node]))]
        while stack:
            current, children = stack[-1]
            child = next(children, None)
            if child is None:
                order.append(current)
                stack.pop()
            elif child not in visited:
                visited.add(child)
                stack.append((child, iter(adjacency[child])))
    return order


def _cycle_components(graph: Graph, index: dict) -> list[list[str]]:
    """Find only strongly connected members, even in graphs containing blocked work."""
    visited = set()
    cycles = []
    for node in reversed(_finish_order(graph.dependents)):
        if node in visited:
            continue
        visited.add(node)
        members = []
        stack = [node]
        while stack:
            current = stack.pop()
            members.append(current)
            children = graph.requires[current] - visited
            visited.update(children)
            stack.extend(children)
        if len(members) > 1:
            cycles.append(sorted(members, key=index.__getitem__))
    return sorted(cycles, key=lambda members: index[members[0]])


def _stop_causes(roots: dict, dependents: dict) -> dict[str, set[str]]:
    causes = {task_id: {task_id} for task_id in roots}
    queue = deque((task_id, task_id) for task_id in roots)
    while queue:
        task_id, cause = queue.popleft()
        for dependent in dependents[task_id]:
            prior = causes.setdefault(dependent, set())
            if cause not in prior:
                prior.add(cause)
                queue.append((dependent, cause))
    return causes


def _blocked_reason(task_id: str, roots: dict, causes: set[str]) -> str:
    if task_id in roots:
        return roots[task_id]
    if any(roots[cause] in {'invalid', 'invalid-dependency'} for cause in causes):
        return 'invalid-dependency'
    if any(roots[cause] == 'cycle' for cause in causes):
        return 'dependency-cycle'
    return 'blocked-by-parked'


def _order_viable(graph: Graph, viable: set[str]) -> tuple[list[str], dict]:
    pending = {task_id: len(graph.requires[task_id] & viable) for task_id in viable}
    ready = [task_id for task_id in graph.tasks if task_id in viable and not pending[task_id]]
    order = ready.copy()
    for task_id in order:
        for dependent in graph.dependents[task_id] & viable:
            pending[dependent] -= 1
            if not pending[dependent]:
                order.append(dependent)
    descendants = {}
    ranks = {}
    urgent_bit = 1
    for task_id in reversed(order):
        children = graph.dependents[task_id] & viable
        mask = 0
        for child in children:
            mask |= descendants[child]
        urgent = graph.tasks[task_id]['urgent']
        tier = 1 if children and (urgent or mask) else 2 if urgent else 3
        ranks[task_id] = (tier, mask.bit_count())
        if urgent:
            mask |= urgent_bit
            urgent_bit <<= 1
        descendants[task_id] = mask
    return ready, ranks


def _completion_causes(graph: Graph, roots: dict, index: dict) -> dict[str, set[str]]:
    causes = _stop_causes(roots, graph.dependents)
    new_roots = False
    for task_id, task in graph.tasks.items():
        if task['state'] != 'done' or task_id in causes:
            continue
        pending = [dep for dep in graph.requires[task_id] if graph.tasks[dep]['state'] != 'done']
        if pending:
            graph.reject('done-with-unaccepted-prerequisite', task_id, prerequisites=sorted(pending, key=index.__getitem__))
            roots[task_id] = 'invalid'
            new_roots = True
    return _stop_causes(roots, graph.dependents) if new_roots else causes


def schedule(tasks: list[dict]) -> dict:
    """Rank runnable IDs while preserving roots and transitive blocks for diagnosis."""
    if not isinstance(tasks, list):
        raise ValueError('tasks must be a list')
    graph = _make_graph(tasks)
    index = {task_id: position for position, task_id in enumerate(graph.tasks)}
    cycles = _cycle_components(graph, index)
    roots = {task_id: 'cycle' for cycle in cycles for task_id in cycle}
    for cycle in cycles:
        graph.issues.append({'code': 'cycle', 'id': cycle[0], 'members': cycle})
    for task_id, task in graph.tasks.items():
        if task_id in graph.invalid:
            roots[task_id] = 'invalid'
        elif task['state'] in RUNTIME_STOPS:
            roots[task_id] = task['state']
        elif task_id in graph.unidentified:
            roots[task_id] = 'invalid-dependency'
    causes = _completion_causes(graph, roots, index)
    viable = [task_id for task_id, task in graph.tasks.items() if task_id not in causes and task['state'] != 'done']
    ready, ranks = _order_viable(graph, set(viable))
    ready.sort(key=lambda task_id: (
        graph.tasks[task_id]['state'] != PARTIAL,
        ranks[task_id][0], -ranks[task_id][1],
        -SEVERITY[graph.tasks[task_id]['sev']], index[task_id],
    ))
    blocked = {task_id: _blocked_reason(task_id, roots, causes[task_id]) for task_id in graph.tasks if task_id in causes}
    ready_ids = set(ready)
    for task_id in viable:
        if task_id not in ready_ids:
            blocked[task_id] = 'waiting-dependencies'
    return {
        'ready': ready,
        'blocked': blocked,
        'tiers': {task_id: ranks[task_id][0] for task_id in viable},
        'issues': graph.issues,
        'causes': {task_id: sorted(causes[task_id], key=index.__getitem__) for task_id in graph.tasks if task_id in causes},
        'cycles': cycles,
        'viable': viable,
    }
