import sys
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from fiwb_core.planner import schedule
from fiwb_core.sources import scan

ROOT = Path(__file__).resolve().parents[1]


class SourcesTest(unittest.TestCase):
    def test_fixture_has_seven_tasks(self):
        fixture = (ROOT / 'testing/fixture-plan.md').read_text(encoding='utf-8')
        result = scan(fixture)
        tasks = result['tasks']
        self.assertEqual([task['id'] for task in tasks], [f'T{i}' for i in range(1, 8)])
        self.assertEqual(sum(len(task['steps']) for task in tasks), 12)
        self.assertEqual(tasks[0]['locations']['task'], 6)
        self.assertEqual(tasks[0]['locations']['checkboxes'], [9, 10, 11])
        self.assertEqual(tasks[2]['deps'], ['T1'])
        self.assertTrue(tasks[0]['urgent'])
        self.assertFalse(tasks[3]['urgent'])
        self.assertEqual(tasks[4]['sev'], 'low')
        self.assertEqual(result['issues'], [])
        partial = scan(fixture.replace('- [ ] Step 1:', '- [x] Step 1:', 1))
        self.assertEqual(partial['tasks'][0]['state'], 'pending')
        self.assertTrue(partial['tasks'][0]['steps'][0]['checked'])
        self.assertEqual(partial['revision'], result['revision'])

    def test_fenced_plan_has_no_open_tasks(self):
        historical = (ROOT / 'PLAN.md').read_text(encoding='utf-8')
        tasks = scan(historical)['tasks']
        self.assertEqual([task['id'] for task in tasks], [f'T{i}' for i in range(1, 8)])
        self.assertEqual(schedule(tasks)['ready'], [])
        self.assertTrue(all(task['state'] == 'done' for task in tasks))
        sample = '''````markdown
### Task 6: example
- [ ] S9 fake
```
- [ ] W9 fake
````
~~~~
~~~
- [ ] T9 fake
~~~~
> ### Task 8: quote
> - [ ] Step 1: fake
> <!-- ignored quote
    - [ ] T6 indented code
\t- [ ] T4 indented code
<!-- multi-line example
- [ ] S5 fake
-->
- [ ] S1 execute only this
'''
        self.assertEqual([task['id'] for task in scan(sample)['tasks']], ['S1'])

    def test_formats_use_original_ids_and_locations(self):
        flat = scan('''- [ ] **S1**: Read the `<!--` marker [unblocks: W2]
  - [x] Inspect previously verified prerequisite
  - [ ] Confirm path
- [ ] `W2` — Write next [depends: S1] [sev:high]
- [ ] S3: Publish nothing
''')
        tasks = flat['tasks']
        self.assertEqual([task['id'] for task in tasks], ['S1', 'W2', 'S3'])
        self.assertEqual(tasks[0]['title'], 'Read the `<!--` marker')
        self.assertEqual(tasks[0]['locations'], {'task': 1, 'checkboxes': [1, 2, 3], 'log': None})
        self.assertEqual([step['checked'] for step in tasks[0]['steps']], [True, False])
        self.assertEqual(tasks[1]['deps'], ['S1'])
        self.assertEqual(tasks[0]['unblocks'], ['W2'])
        self.assertEqual(schedule(tasks)['ready'], ['S1', 'S3'])
        headings = scan('### Tarea 1: Nombre\n- [ ] Paso 1\n### Task W2: Write\n- [ ] Step 1\n')
        self.assertEqual([task['id'] for task in headings['tasks']], ['T1', 'W2'])

    def test_legacy_reconciliation(self):
        historical = (ROOT / 'docs/superpowers/plans/2026-09-02-codex-runtime-adapter.md').read_text(encoding='utf-8')
        result = scan(historical)
        self.assertEqual([(task['id'], task['state']) for task in result['tasks']], [(f'T{i}', 'done') for i in range(1, 6)])
        self.assertEqual([record['id'] for record in result['log']], ['T3', 'T4'])
        self.assertIsNone(result['base'])
        self.assertIn('missing-base', {issue['code'] for issue in result['issues']})
        self.assertEqual(schedule(result['tasks'])['ready'], [])

    def test_latest_log_and_revision_are_independent_of_bookkeeping(self):
        original = '- [ ] S1 Implement\n- [ ] S2 Observe [depends: S1]\n\n## Appendix\nCriteria\n'
        progress = original.replace('[ ] S1', '[x] S1').replace('## Appendix', r'''## FIWB run-log

| T | tier | mode | model | commit | state | details |
|---|---:|---|---|---|---|---|
| S1 | 3 | INLINE | main | — | parked: needs-user | base: main@0123456789abcdef0123456789abcdef01234567 · left \| right |
| S1 | 3 | INLINE | main | — | done | verified \| observed |

## Appendix''')
        result = scan(progress)
        self.assertEqual(result['revision'], scan(original)['revision'])
        self.assertEqual(result['base'], 'main@0123456789abcdef0123456789abcdef01234567')
        self.assertEqual([entry['state'] for entry in result['log']], ['parked: needs-user', 'done'])
        self.assertIn(r'verified \| observed', result['log'][1]['raw'])
        self.assertEqual(result['log'][1]['cells'][-1], 'verified | observed')
        self.assertEqual(result['tasks'][0]['locations']['log'], 9)
        self.assertEqual(schedule(result['tasks'])['ready'], ['S2'])
        modified = progress.replace('Criteria\n', 'Replacement criteria\n')
        self.assertNotEqual(scan(modified)['revision'], result['revision'])
        self.assertNotEqual(scan(progress.replace('depends: S1', 'depends: T1'))['revision'], result['revision'])

    def test_bad_records_and_unknown_ids_do_not_dispatch_affected_tasks(self):
        result = scan('''- [x] S1 Check contradiction
- [ ] S2 Depends on a bad state [depends: S1]
- [ ] S3 Has malformed row
- [ ] S4 Independent
- [ ] S5 Spelling error
- [ ] S6 Accepted log but open box
- [ ] No explicit ID

## FIWB run-log
| S1 | 3 | SDD | app | — | parked: hard-stop | older, could be valid |
| S1 | 3 | SDD | app | — | parked: needs-user | checked contradiction |
| S3 | 3 | SDD | app | — | parked: fix-loop-exhausted | unescaped | bar |
| S5 | 3 | SDD | app | — | done-ish | invalid |
| S6 | 3 | SDD | app | — | done | unchecked contradiction |
| W9 | 3 | SDD | app | — | done | unknown |
''')
        self.assertEqual([task['state'] for task in result['tasks']], ['invalid', 'pending', 'invalid', 'pending', 'invalid', 'invalid'])
        self.assertEqual(schedule(result['tasks'])['ready'], ['S4'])
        codes = {item['code'] for item in result['issues']}
        self.assertTrue({'checkbox-log-conflict', 'malformed-log-row', 'invalid-log-state', 'unknown-log-id', 'missing-id'} <= codes)

    def test_duplicates_and_malformed_tags_remain_visible(self):
        result = scan('''- [ ] S1 First [depends: A, A]
- [ ] S1 Second [unblocks: S2]
- [ ] S2 Dependent
- [ ] S3 Independent `[asap]` [sev:low]
- [ ] S4 Bad dependency [depends:]
''')
        self.assertIn('duplicate-id', {item['code'] for item in result['issues']})
        self.assertIn('invalid-tag', {item['code'] for item in result['issues']})
        self.assertFalse(result['tasks'][3]['urgent'])
        self.assertEqual(schedule(result['tasks'])['ready'], ['S3'])

    def test_malformed_dependency_is_never_silently_removed(self):
        result = scan('''- [ ] S1 Change [depends: T1
- [ ] S2 Check [depends: ,]
- [ ] S3 Read `[depends: T1`
- [ ] S4 Use [depends](relative.md)
''')
        self.assertEqual(schedule(result['tasks'])['ready'], ['S3', 'S4'])
        self.assertEqual({issue['id'] for issue in result['issues']}, {'S1', 'S2'})

    def test_formatted_flat_ids_and_nested_tab_steps(self):
        result = scan('''- [ ] **S1: Review configuration** [asap]
  -\t[x] Review saved evidence
    - [ ] Check remaining behavior
    ```md
    - [ ] W9 Example
    ```
- [ ] **W1: record result**
''')
        self.assertEqual([unit['id'] for unit in result['tasks']], ['S1', 'W1'])
        self.assertEqual(result['tasks'][0]['title'], 'Review configuration')
        self.assertEqual(result['tasks'][0]['locations']['checkboxes'], [1, 2, 3])
        self.assertEqual([step['checked'] for step in result['tasks'][0]['steps']], [True, False])

    def test_invalid_base_is_preserved_only_as_raw_history(self):
        result = scan('''- [x] S1 Accepted work

## FIWB run-log
| S1 | 3 | INLINE | main | — | done | base: branch@unknown · Observed |
''')
        self.assertIsNone(result['base'])
        self.assertIn('branch@unknown', result['log'][0]['raw'])
        self.assertIn('invalid-base', {issue['code'] for issue in result['issues']})
        self.assertEqual(result['tasks'][0]['state'], 'done')

    def test_plan_with_no_independent_task_is_not_dispatchable(self):
        result = scan('''# Reviewed actions
- Reference checklist
  - [ ] S1 Snippet

### Task 2: No checkbox or acceptance log
''')
        self.assertEqual(schedule(result['tasks'])['ready'], [])
        self.assertIn('missing-checkbox', {issue['code'] for issue in result['issues']})

    def test_bom_and_platform_newlines_preserve_revision_and_locations(self):
        original = '- [ ] S1 Review\n- [x] W1 Complete\n'
        portable = '\ufeff' + original.replace('\n', '\r\n')
        self.assertEqual(scan(original), scan(portable))

    def test_incomplete_reverse_reference_preserves_its_blocked_closure(self):
        result = scan('''- [ ] W1 Precondition [unblocks: S1
- [ ] S1 Dependent with only a reverse edge
- [ ] W2 Independent
''')
        self.assertEqual(schedule(result['tasks'])['ready'], ['W2'])

    def test_modern_checked_task_without_row_requires_reconciliation(self):
        result = scan('''- [x] S1 Confirmed result
- [x] S2 Unrecorded result
- [ ] W1 Uses that result [depends: S2]
- [ ] W2 Independent

## FIWB run-log
| S1 | 3 | INLINE | main | — | done | base: main@0123456789abcdef0123456789abcdef01234567 |
''')
        self.assertEqual([unit['state'] for unit in result['tasks']], ['done', 'invalid', 'pending', 'pending'])
        self.assertIn(('missing-acceptance-row', 'S2'), {(issue['code'], issue['id']) for issue in result['issues']})
        self.assertEqual(schedule(result['tasks'])['ready'], ['W2'])

    def test_duplicate_log_sections_preserve_distinct_rows_and_latest_state(self):
        result = scan('''- [x] S1 Accepted after a stop
- [ ] W1 Independent

## FIWB run-log
| S1 | 3 | INLINE | main | — | parked: needs-user | base: main@0123456789abcdef0123456789abcdef01234567 |

## FIWB run-log
| T | tier | mode | model | commit | state | details |
|---|---:|---|---|---|---|---|
| S1 | 3 | INLINE | main | — | done | Observed |
''')
        self.assertEqual([entry['state'] for entry in result['log']], ['parked: needs-user', 'done'])
        self.assertIn('duplicate-log-section', {issue['code'] for issue in result['issues']})
        self.assertEqual(schedule(result['tasks'])['ready'], ['W1'])

    def test_unattributed_log_row_does_not_release_unrecorded_work(self):
        result = scan('''- [ ] S1 Attributed partial result
- [ ] W1 May have been parked
- [ ] W2 Depends on unrecorded work [depends: W1]

## FIWB run-log
| S1 | 3 | INLINE | main | — | partial: context-ceiling | saved |
|  | 3 | INLINE | main | — | parked: hard-stop | unidentified |
''')
        self.assertEqual(schedule(result['tasks'])['ready'], ['S1'])
        self.assertIn('malformed-log-row', {issue['code'] for issue in result['issues']})
        self.assertIn(('unattributed-progress', 'W1'), {(issue['code'], issue['id']) for issue in result['issues']})

    def test_unclosed_fence_marks_only_the_open_task_uncertain(self):
        result = scan('''### Task 1: Independent earlier task
- [ ] Step 1: Check

### Task 2: Truncated record
- [ ] Step 1: Check visible
````md
```
### Task 3: Hidden within unclosed fence
- [ ] Step 1: Must stay hidden
''')
        self.assertEqual([unit['id'] for unit in result['tasks']], ['T1', 'T2'])
        self.assertIn({'code': 'unclosed-fence', 'id': 'T2', 'line': 6}, result['issues'])
        self.assertEqual(schedule(result['tasks'])['ready'], ['T1'])

    def test_modern_log_cannot_confirm_or_resume_a_task_without_a_checkbox(self):
        for state in ('done', 'partial: context-ceiling'):
            with self.subTest(state=state):
                result = scan(f'''### Task 1: Prepare

### Task 2: Use preparation [depends: T1]
- [ ] Step 1: Change

### Task 3: Independent
- [ ] Step 1: Verify

## FIWB run-log
| T1 | 3 | INLINE | main | — | {state} | base: main@0123456789abcdef0123456789abcdef01234567 |
''')
                self.assertEqual(result['tasks'][0]['state'], 'invalid')
                self.assertIn(('missing-checkbox', 'T1'), {(issue['code'], issue['id']) for issue in result['issues']})
                self.assertEqual(schedule(result['tasks'])['ready'], ['T3'])

    def test_legacy_done_row_without_checkbox_stays_observed(self):
        result = scan('''### Task 1: Existing result

### Task 2: Use existing result [depends: T1]
- [ ] Step 1: Change

## FIWB run-log
| T1 | 3 | INLINE | main | — | done | historical acceptance |
''')
        self.assertEqual(result['tasks'][0]['state'], 'done')
        self.assertEqual(schedule(result['tasks'])['ready'], ['T2'])

    def test_anonymous_source_prerequisite_keeps_its_reverse_dependents_held(self):
        result = scan('''- [ ] Prepare [unblocks: T2]
- [ ] T2 Use preparation
- [ ] T3 Uses the result [depends: T2]
- [ ] T4 Independent
''')
        self.assertEqual([unit['id'] for unit in result['tasks']], ['T2', 'T3', 'T4'])
        self.assertIn(('missing-id', None), {(issue['code'], issue['id']) for issue in result['issues']})
        self.assertEqual(result['tasks'][0]['unattributed_prerequisites'], [1])
        for claimed_state in ('pending', 'done'):
            result['tasks'][0]['state'] = claimed_state
            scheduled = schedule(result['tasks'])
            self.assertEqual(scheduled['ready'], ['T4'])
            self.assertEqual(set(scheduled['blocked']), {'T2', 'T3'})

    def test_work_added_after_run_log_changes_revision_and_stays_visible(self):
        original = '''- [x] T1 Completed
## FIWB run-log
| T1 | 3 | INLINE | main | — | done | base: main@0123456789abcdef0123456789abcdef01234567 |
'''
        fenced = '''````md
### Task 8: Example heading
- [ ] Step 1: Example
```
- [ ] T9 Example flat task
````
'''
        baseline = scan(original)
        self.assertEqual(scan(original + fenced)['revision'], baseline['revision'])
        for extra in ('### Task 2: Extra\n- [ ] Step 1: Act\n', '- [ ] T2 Extra\n'):
            with self.subTest(extra=extra):
                amended = scan(original + fenced + '\n' + extra)
                self.assertEqual([unit['id'] for unit in amended['tasks']], ['T1', 'T2'])
                self.assertEqual([entry['id'] for entry in amended['log']], ['T1'])
                self.assertNotEqual(amended['revision'], baseline['revision'])
                self.assertEqual(schedule(amended['tasks'])['ready'], ['T2'])


if __name__ == '__main__':
    unittest.main()
