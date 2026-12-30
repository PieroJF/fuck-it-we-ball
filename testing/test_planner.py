import itertools
import sys
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from fiwb_core.planner import schedule
from fiwb_core.sources import scan


def task(task_id, *deps, **fields):
    return {'id': task_id, 'deps': list(deps), **fields}


class PlannerTest(unittest.TestCase):
    def test_t1_outside_cycle_never_dispatches(self):
        result = schedule([task('T1', 'T2'), task('T2', 'T3'), task('T3', 'T2'), task('T4')])
        self.assertEqual(result['ready'], ['T4'])
        self.assertEqual(result['cycles'], [['T2', 'T3']])
        self.assertEqual(result['blocked'], {'T1': 'dependency-cycle', 'T2': 'cycle', 'T3': 'cycle'})
        self.assertEqual(result['causes']['T1'], ['T2', 'T3'])

    def test_invalid_inputs_keep_unrelated_work_available(self):
        tasks = [task('A', 'A'), task('B', 'Z'), task('C', 'D'), task('D'), task('D', unblocks=['E']),
                 task('E'), task('F', 'G'), task('G', state='mystery'), task('H'),
                 task('W1', unblocks=['S1', 'S1']), task('S1'), task('J', urgent='false'),
                 {'title': 'missing ID'}, task('W3', unblocks=['W2']), task('W4', deps='W3')]
        result = schedule(tasks)
        self.assertEqual(result['ready'], ['H'])
        self.assertTrue({'self-dependency', 'missing-reference', 'duplicate-id', 'invalid-state', 'duplicate-reference',
                         'invalid-urgent', 'invalid-references', 'missing-id'} <= {item['code'] for item in result['issues']})
        self.assertEqual(set(result['blocked']), {item['id'] for item in tasks if 'id' in item} - {'H'})

    def test_all_four_node_graphs(self):
        dag_counts = []
        for size in range(2, 5):
            ids = [f'T{i}' for i in range(size)]
            edges = list(itertools.permutations(range(size), 2))
            acyclic = 0
            for mask in range(1 << len(edges)):
                tasks = [task(task_id) for task_id in ids]
                for bit, (source, target) in enumerate(edges):
                    if mask & (1 << bit):
                        tasks[target]['deps'].append(ids[source])
                expected = set(ids)
                while expected:
                    leaves = {item['id'] for item in tasks if item['id'] in expected and not expected.intersection(item['deps'])}
                    if not leaves:
                        break
                    expected -= leaves
                done = set()
                while True:
                    result = schedule(tasks)
                    if not result['ready']:
                        break
                    self.assertTrue(all(set(tasks[ids.index(selected)]['deps']) <= done for selected in result['ready']))
                    selected = result['ready'][0]
                    tasks[ids.index(selected)]['state'] = 'done'
                    done.add(selected)
                self.assertEqual(set(ids) - done, expected, (size, mask))
                acyclic += not expected
            dag_counts.append(acyclic)
        self.assertEqual(dag_counts, [3, 25, 543])

    def test_distinct_urgent_descendants_and_source_ties(self):
        tasks = [task('B', unblocks=['V']), task('A', sev='high'), task('D', 'A'), task('C', 'A'),
                 task('U', 'C', 'D', urgent=True), task('V', urgent=True)]
        self.assertEqual(schedule(tasks)['ready'], ['A', 'B'])
        tasks[1]['sev'] = 'med'
        self.assertEqual(schedule(tasks)['ready'], ['B', 'A'])
        self.assertEqual(schedule(tasks)['tiers'], {'B': 1, 'A': 1, 'D': 1, 'C': 1, 'U': 2, 'V': 2})
        self.assertEqual(schedule([task('S1', files=['shared']), task('W1', files=['shared'])])['ready'], ['S1', 'W1'])

    def test_blocked_urgency_cannot_pull_in_an_unrelated_prerequisite(self):
        result = schedule([task('A'), task('P', state='parked: hard-stop'), task('B', urgent=True),
                           task('U', 'P', 'A', urgent=True)])
        self.assertEqual(result['ready'], ['B', 'A'])
        self.assertEqual(result['viable'], ['A', 'B'])
        self.assertEqual(result['tiers'], {'A': 3, 'B': 2})
        self.assertEqual(result['causes'], {'P': ['P'], 'U': ['P']})

    def test_transitive_release(self):
        tasks = [task('A', state='parked: needs-user'), task('B', 'A', state='parked: blocked-by-parked'),
                 task('C', 'B', 'D'), task('D', state='parked: arch-deviation'), task('E', 'B', 'D', state='parked: hard-stop')]
        first = schedule(tasks)
        self.assertEqual(first['ready'], [])
        self.assertEqual(first['causes']['C'], ['A', 'D'])
        self.assertEqual(first['blocked']['E'], 'parked: hard-stop')
        self.assertEqual(first['cycles'], [])
        tasks[0]['state'] = 'done'
        self.assertEqual(schedule(tasks)['ready'], ['B'])
        tasks[1]['state'] = 'done'
        self.assertEqual(schedule(tasks)['ready'], [])
        tasks[3]['state'] = 'done'
        self.assertEqual(schedule(tasks)['ready'], ['C'])
        self.assertEqual(schedule(tasks)['blocked']['E'], 'parked: hard-stop')

    def test_long_chains_without_recursion(self):
        tasks = [task('T0')] + [task(f'T{i}', f'T{i-1}') for i in range(1, 3500)]
        tasks[-1]['urgent'] = True
        result = schedule(tasks)
        self.assertEqual(result['ready'], ['T0'])
        self.assertEqual(result['tiers']['T0'], 1)
        self.assertEqual(result['tiers']['T3499'], 2)
        tasks[0]['state'] = 'parked: needs-user'
        result = schedule(tasks)
        self.assertEqual(result['tiers'], {})
        self.assertEqual(result['causes']['T3499'], ['T0'])

    def test_fixture_order_after_controller_classification(self):
        fixture_path = Path(__file__).with_name('fixture-plan.md')
        tasks = scan(fixture_path.read_text(encoding='utf-8'))['tasks']
        tasks[3]['urgent'] = True
        tasks[5]['state'] = tasks[6]['state'] = 'parked: hard-stop'
        actual = []
        for _ in range(5):
            selected = schedule(tasks)['ready'][0]
            actual.append(selected)
            next(item for item in tasks if item['id'] == selected)['state'] = 'done'
        self.assertEqual(actual, ['T1', 'T2', 'T4', 'T3', 'T5'])
        self.assertEqual(schedule(tasks)['ready'], [])

    def test_resume_partial_only_when_eligible(self):
        tasks = [task('T1', urgent=True), task('S1', 'T1', state='partial: context-ceiling'),
                 task('W1', state='partial: context-ceiling'), task('T2', state='unapproved'),
                 task('T3', 'T2')]
        result = schedule(tasks)
        self.assertEqual(result['ready'], ['W1', 'T1'])
        self.assertEqual(result['causes']['T3'], ['T2'])
        self.assertEqual(result['blocked']['S1'], 'waiting-dependencies')

    def test_anonymous_definition_holds_its_identifiable_dependents(self):
        tasks = [{'unblocks': ['T2']}, task('T2'), task('T3', 'T2'), task('T4')]
        for claimed_state in ('pending', 'done'):
            tasks[1]['state'] = claimed_state
            scheduled = schedule(tasks)
            self.assertEqual(scheduled['ready'], ['T4'])
            self.assertEqual(scheduled['blocked'], {'T2': 'invalid-dependency', 'T3': 'invalid-dependency'})
            self.assertTrue(any(issue['code'] == 'missing-id' for issue in scheduled['issues']))

    def test_done_claim_cannot_skip_an_unaccepted_prerequisite(self):
        tasks = [task('T1'), task('T2', 'T1', state='done'), task('T3', 'T2'), task('T4')]
        scheduled = schedule(tasks)
        self.assertEqual(scheduled['ready'], ['T1', 'T4'])
        self.assertEqual(scheduled['blocked'], {'T2': 'invalid', 'T3': 'invalid-dependency'})
        self.assertTrue(any(issue['code'] == 'done-with-unaccepted-prerequisite' for issue in scheduled['issues']))
        tasks[0]['state'] = 'done'
        self.assertEqual(schedule(tasks)['ready'], ['T3', 'T4'])


if __name__ == '__main__':
    unittest.main()
