"""Extract executable units and historical progress from FIWB Markdown plans."""

import hashlib
import re
from collections import Counter
from collections.abc import Iterator

from .planner import ID, LOG_STATES, SEVERITY, STOP_STATES, state_name


_HEADING = re.compile(r'(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?$')
_FENCE = re.compile(r'(`{3,}|~{3,})(.*)$')
_LIST = re.compile(r'(?:[-*+]|[0-9]+[.)])[ \t]+')
_CHECKBOX = re.compile(r'\[([ xX])\](?:[ \t]+(.*)|$)')
_CHECK_MARK = re.compile(r'(^[ \t]*(?:#{1,6}|[-*+]|[0-9]+[.)])[ \t]+\[)[ xX](\])')
_EXPLICIT_ID = r'(?:[A-Za-z]+[0-9]+[A-Za-z0-9]*|[A-Z]|[0-9]+)'
_UNIT = re.compile(
    rf'^(?:\*\*({_EXPLICIT_ID})\*\*|`({_EXPLICIT_ID})`|({_EXPLICIT_ID}))'
    r'(?=$|[\s:.)—–-])(?:[ \t]*[:.)—–-][ \t]*|[ \t]+)?(.*)$'
)
_TASK_PREFIX = re.compile(r'(?:Task|Tarea)\b[ \t]*', re.IGNORECASE)
_TAG = re.compile(r'(?<!\\)\[(asap|sev|depends|unblocks)(?=\s|:|\])([^\]\n]*)\](?!\()', re.IGNORECASE)
_UNCLOSED_TAG = re.compile(r'(?<!\\)\[(asap|sev|depends|unblocks)(?=\s|:|$)([^\]]*)$', re.IGNORECASE)
_BASE = re.compile(r'(?:[^\s;]+[ \t]+)?[^\s;]+@(?:[0-9a-f]{40}|[0-9a-f]{64})', re.IGNORECASE)


def _mask_code(line: str) -> str:
    spans = list(re.finditer(r'`+', line))
    next_run = {}
    paired = {}
    for index in range(len(spans) - 1, -1, -1):
        length = len(spans[index][0])
        if length in next_run:
            paired[index] = next_run[length]
        next_run[length] = index
    masked = list(line)
    index = 0
    while index < len(spans):
        if index in paired:
            start = spans[index].start()
            index = paired[index]
            end = spans[index].end()
            masked[start:end] = ' ' * (end - start)
        index += 1
    return ''.join(masked)


def _strip_comments(line: str, opened: bool) -> tuple[str, bool]:
    if not opened and '<!--' not in line:
        return line, False
    parts = []
    offset = 0
    while offset < len(line):
        if opened:
            closing = line.find('-->', offset)
            if closing < 0:
                return ''.join(parts), True
            offset = closing + 3
            opened = False
        else:
            opening = _mask_code(line[offset:]).find('<!--')
            if opening < 0:
                parts.append(line[offset:])
                break
            parts.append(line[offset:offset + opening])
            offset += opening + 4
            opened = True
    return ''.join(parts), opened


def _content_lines(lines: list[str], unclosed_fences: list[int]) -> Iterator[tuple[int, int, int, str]]:
    """Yield visible plan lines together with their indentation and source locations."""
    fence = None
    comment = False
    list_margins = []
    for number, raw in enumerate(lines, 1):
        content = raw.lstrip(' \t')
        if not content:
            continue
        indent = len(raw[:len(raw) - len(content)].expandtabs(4))
        while list_margins and indent < list_margins[-1]:
            list_margins.pop()
        margin = list_margins[-1] if list_margins else 0
        if fence:
            character, length, fence_margin, _ = fence
            if indent >= fence_margin:
                if indent <= fence_margin + 3 and re.fullmatch(rf'{character}{{{length},}}[ \t]*', content):
                    fence = None
                continue
            fence = None
        if not comment and (indent >= margin + 4 or content.startswith('>')):
            continue
        content, comment = _strip_comments(content, comment)
        content = content.strip()
        if not content:
            continue
        opening = _FENCE.fullmatch(content)
        if opening and (opening[1][0] == '~' or '`' not in opening[2]):
            fence = (opening[1][0], len(opening[1]), margin, number)
            continue
        item = _LIST.match(content)
        if item:
            list_margins.append(len((' ' * indent + item[0]).expandtabs(4)))
        yield number, indent, margin, content
    if fence:
        unclosed_fences.append(fence[3])


def _invalid_tag(task: dict, issues: list, field: str) -> None:
    task['state'] = 'invalid'
    issues.append({'code': 'invalid-tag', 'id': task['id'], 'line': task['locations']['task'], 'field': field})


def _record_references(task: dict, field: str, value: str) -> bool:
    references = re.split(r'[\s,]+', value[1:].strip())
    valid = [reference for reference in references if ID.fullmatch(reference)]
    task['deps' if field == 'depends' else field].extend(valid)
    return len(valid) == len(references)


def _tags(title: str, task: dict, issues: list) -> str:
    visible = _mask_code(title)
    spans = list(_TAG.finditer(visible))
    unfinished = _UNCLOSED_TAG.search(visible)
    if unfinished:
        field = unfinished[1].casefold()
        value = unfinished[2].strip()
        _invalid_tag(task, issues, field)
        if field in {'depends', 'unblocks'} and value.startswith(':'):
            _record_references(task, field, value)
    used = set()
    for match in spans:
        field = match[1].casefold()
        value = match[2].strip()
        if field == 'asap' and not value:
            task['urgent'] = True
        elif field == 'sev' and field not in used and value.startswith(':'):
            severity = value[1:].strip().casefold()
            if severity in SEVERITY:
                task[field] = severity
            else:
                _invalid_tag(task, issues, field)
        elif field in {'depends', 'unblocks'} and value.startswith(':'):
            if not _record_references(task, field, value):
                _invalid_tag(task, issues, field)
        else:
            _invalid_tag(task, issues, field)
        used.add(field)
    end = len(title)
    parts = []
    for match in reversed(spans):
        parts.append(title[match.end():end])
        end = match.start()
    parts.append(title[:end])
    return ''.join(reversed(parts)).strip()


def _new_task(task_id: str | None, title: str, line: int, issues: list) -> dict:
    task = {
        'id': task_id, 'title': '', 'deps': [], 'unblocks': [], 'urgent': False, 'sev': 'med',
        'state': 'pending', 'steps': [], 'locations': {'task': line, 'checkboxes': [], 'log': None},
    }
    task['title'] = _tags(title, task, issues)
    return task


def _unit(text: str) -> tuple[str, str] | None:
    match = _UNIT.fullmatch(text)
    if not match and text.startswith('**'):
        bold = re.match(r'^\*\*(.+?)\*\*(.*)$', text)
        if bold:
            match = _UNIT.fullmatch(bold[1] + bold[2])
    if match:
        return next(task_id for task_id in match.groups()[:3] if task_id is not None), match[4].strip()
    return None


def _heading_unit(title: str) -> tuple[str, str] | None:
    title = title.removeprefix('**').removesuffix('**') if title.startswith('**') else title
    prefix = _TASK_PREFIX.match(title)
    if prefix:
        unit = _unit(title[prefix.end():])
        if not unit:
            return None
        task_id, name = unit
        return f'T{task_id}' if task_id.isdigit() else task_id, name
    if re.match(rf'{_EXPLICIT_ID}[ \t]*[:—–-]', title):
        return _unit(title)
    return None


def _table_cells(content: str) -> list[str]:
    cells = [[]]
    backslashes = 0
    separators = 0
    for char in content:
        if char == '|':
            if backslashes % 2:
                cells[-1].pop()
                cells[-1].append(char)
            else:
                separators += 1
                cells.append([])
        else:
            cells[-1].append(char)
        backslashes = backslashes + 1 if char == '\\' else 0
    if not separators:
        return []
    if not cells[0]:
        cells.pop(0)
    if cells and not cells[-1]:
        cells.pop()
    return [''.join(cell).strip() for cell in cells]


class _Plan:
    def __init__(self, lines: list[str]) -> None:
        self.lines = lines
        self.tasks = []
        self.issues = []
        self.log = []
        self.log_sections = []
        self.current = None
        self.task_level = None
        self.flat_indent = None
        self.log_level = None
        self.log_start = None
        self.unattributed = []
        self.unknown_unblocks = {}
        self.checkbox_marks = {}

    def _issue(self, code: str, task_id: str | None, line: int) -> None:
        self.issues.append({'code': code, 'id': task_id, 'line': line})

    def _start_task(self, unit: tuple[str, str], line: int, checked: bool | None) -> None:
        task_id, title = unit
        task = _new_task(task_id, title, line, self.issues)
        if not task['title']:
            task['state'] = 'invalid'
            self._issue('missing-title', task_id, line)
        if checked is not None:
            self.checkbox_marks[line] = checked
            task['locations']['checkboxes'].append(line)
        self.tasks.append(task)
        self.current = task

    def _unidentified_task(self, title: str, line: int) -> None:
        self._issue('missing-id', None, line)
        task = _new_task(None, title, line, self.issues)
        for target in dict.fromkeys(task['unblocks']):
            self.unknown_unblocks.setdefault(target, []).append(line)

    def _close_log(self, next_line: int) -> None:
        if self.log_start is not None:
            self.log_sections.append((self.log_start, next_line))
            self.log_start = self.log_level = None

    def _read_heading(self, line: int, level: int, title: str) -> None:
        box = _CHECKBOX.fullmatch(title)
        text = (box[2] or '') if box else title
        unit = _heading_unit(text)
        if self.log_level is not None:
            if level > self.log_level and not unit:
                return
            self._close_log(line)
        if title.casefold() == 'fiwb run-log':
            if self.log_sections:
                self._issue('duplicate-log-section', None, line)
            self.log_level, self.log_start = level, line
            self.current = None
            return
        if self.current and (self.task_level is None or level <= self.task_level):
            self.current = None
        if unit:
            self.task_level, self.flat_indent = level, None
            self._start_task(unit, line, box[1] != ' ' if box else None)
        elif _TASK_PREFIX.match(text):
            self.current = None
            self._unidentified_task(text, line)

    def _read_checkbox(self, line: int, indent: int, checked: bool, title: str) -> None:
        if self.current and (self.task_level is not None or indent > self.flat_indent):
            self.checkbox_marks[line] = checked
            self.current['steps'].append({'line': line, 'title': title, 'checked': checked})
            self.current['locations']['checkboxes'].append(line)
            return
        self.current = None
        unit = _unit(title)
        if unit:
            self.task_level, self.flat_indent = None, indent
            self._start_task(unit, line, checked)
        else:
            self._unidentified_task(title, line)

    def _read_log_row(self, line: int, content: str) -> None:
        cells = _table_cells(content)
        if not cells or all(re.fullmatch(r':?-+:?', cell) for cell in cells):
            return
        if (cells[0].casefold() in {'t', 'task', 'tarea', 'id'} and len(cells) > 5
                and cells[5].casefold() in {'state', 'status', 'estado'}):
            return
        task_id = cells[0].strip('`*')
        state = state_name(cells[5]) if len(cells) == 7 else 'invalid'
        if not ID.fullmatch(task_id):
            if not content.startswith('|') and len(cells) < 5:
                return
            task_id = None
        if task_id is None or len(cells) != 7:
            self._issue('malformed-log-row', task_id, line)
            state = 'invalid'
        elif state not in LOG_STATES:
            self._issue('invalid-log-state', task_id, line)
            state = 'invalid'
        self.log.append({'id': task_id, 'line': line, 'state': state, 'cells': cells, 'raw': self.lines[line - 1]})

    def read(self) -> None:
        unclosed_fences = []
        for line, indent, margin, content in _content_lines(self.lines, unclosed_fences):
            heading = _HEADING.fullmatch(content) if not margin else None
            if heading:
                self._read_heading(line, len(heading[1]), heading[2])
                continue
            item = _LIST.match(content)
            box = _CHECKBOX.fullmatch(content[item.end():]) if item else None
            title = (box[2] or '') if box else ''
            if self.log_start is not None:
                if box and not margin and _unit(title):
                    self._close_log(line)
                else:
                    if not margin:
                        self._read_log_row(line, content)
                    continue
            if box and (not margin or self.current):
                self._read_checkbox(line, indent, box[1] != ' ', title)
        for line in unclosed_fences:
            self._issue('unclosed-fence', self.current['id'] if self.current else None, line)
            if self.current:
                self.current['state'] = 'invalid'
            if self.log_start is not None:
                self.unattributed.append(line)
        self._close_log(len(self.lines) + 1)

    def _reconcile_task(self, task: dict, record: dict | None, has_modern_log: bool) -> None:
        locations = task['locations']
        lines = locations['checkboxes']
        checked = bool(lines) and all(self.checkbox_marks[line] for line in lines)
        if record:
            locations['log'] = record['line']
        if task['state'] == 'invalid':
            return
        if lines and self.checkbox_marks.get(locations['task']) and not checked:
            self._issue('checkbox-conflict', task['id'], locations['task'])
            task['state'] = 'invalid'
        elif not lines and (has_modern_log or not record or record['state'] not in STOP_STATES | {'done'}):
            self._issue('missing-checkbox', task['id'], locations['task'])
            task['state'] = 'invalid'
        elif record:
            state = record['state']
            if state != 'invalid' and lines and checked != (state == 'done'):
                self._issue('checkbox-log-conflict', task['id'], record['line'])
                state = 'invalid'
            task['state'] = state
        elif self.unattributed:
            self._issue('unattributed-progress', task['id'], self.unattributed[0])
            task['state'] = 'invalid'
        elif checked and has_modern_log:
            self._issue('missing-acceptance-row', task['id'], locations['task'])
            task['state'] = 'invalid'
        elif checked:
            task['state'] = 'done'

    def _declared_base(self) -> tuple[str | None, bool]:
        if not self.log_sections:
            return None, False
        declarations = {}
        has_declaration = False
        for entry in self.log:
            cells = entry['cells']
            if len(cells) != 7 or not cells[6].startswith('base:'):
                continue
            has_declaration = True
            base = cells[6][5:].partition(' · ')[0].strip()
            if all(_BASE.fullmatch(ref.strip()) for ref in base.split(';')):
                declarations[entry['line']] = base
            else:
                self._issue('invalid-base', None, entry['line'])
        first = self.log[0] if self.log else None
        base = declarations.get(first['line']) if first and first['id'] is not None else None
        if len(set(declarations.values())) > 1:
            self._issue('conflicting-base', None, self.log_sections[0][0])
            base = None
        elif base is None and (not first or len(first['cells']) != 7 or not first['cells'][6].startswith('base:')):
            self._issue('missing-base', None, self.log_sections[0][0])
        return base, has_declaration

    def reconcile(self) -> str | None:
        counts = Counter(task['id'] for task in self.tasks)
        for task in self.tasks:
            if counts[task['id']] > 1:
                self._issue('duplicate-id', task['id'], task['locations']['task'])
                task['state'] = 'invalid'
        latest = {}
        for entry in self.log:
            task_id = entry['id']
            if task_id is None:
                self.unattributed.append(entry['line'])
            elif task_id not in counts:
                self._issue('unknown-log-id', task_id, entry['line'])
                if len(entry['cells']) != 7:
                    self.unattributed.append(entry['line'])
            else:
                latest[task_id] = entry
        base, has_modern_log = self._declared_base()
        for task in self.tasks:
            self._reconcile_task(task, latest.get(task['id']), has_modern_log)
            lines = self.unknown_unblocks.get(task['id'])
            if lines:
                task['unattributed_prerequisites'] = lines.copy()
                for line in lines:
                    self._issue('unidentified-prerequisite', task['id'], line)
        return base

    def revision(self) -> str:
        retained = []
        index = 0
        sections = iter(self.log_sections)
        start, stop = next(sections, (None, None))
        while index < len(self.lines):
            line = index + 1
            if line == start:
                index = stop - 1
                start, stop = next(sections, (None, None))
                continue
            text = self.lines[index]
            if line in self.checkbox_marks:
                text = _CHECK_MARK.sub(r'\1 \2', text, count=1)
            retained.append(text)
            index += 1
        canonical = '\n'.join(retained).rstrip('\n')
        return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def scan(text: str) -> dict:
    """Return task locations, parsed progress, diagnostics and the stable plan revision."""
    if not isinstance(text, str):
        raise ValueError('plan text must be a string')
    normalized = text.removeprefix('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    plan = _Plan(normalized.split('\n'))
    plan.read()
    base = plan.reconcile()
    return {'revision': plan.revision(), 'tasks': plan.tasks, 'issues': plan.issues, 'log': plan.log, 'base': base}
