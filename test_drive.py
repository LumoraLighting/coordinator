import copy
import unittest

import drive

ROADMAP = """# Roadmap
## Five rules
1. **Everything is an object.** Text.
## Steps
### A. Foundation
1. **Objects** (1). Done.
   - LUM-001 one
### B. Desk
2. **Theatre** (2). Tracks.
3. **Space** (3).
## Later
- LUM-001 is not a step
"""
BODY = """Goal.

### LUM-002 First
Model: haiku
Do this.

### LUM-003 Second
Model: sonnet
Depends on LUM-002
Do that.

### LUM-004 Third
Model: sonnet
Do more.
"""


def issue(number, title, body='', **more):
    return dict(dict(number=number, title=title, body=body, state='open', state_reason=None,
                     user=dict(login=drive.MAINTAINER), labels=[], assignees=[],
                     html_url=f'u/{number}'), **more)


def done(number, title):
    return issue(number, title, state='closed', state_reason='completed')


class Fake(drive.GitHub):
    def __init__(self):
        self.step = issue(10, 'STEP-2 — Theatre', BODY)
        self.all = [done(1, 'LUM-001 one'), self.step]
        self.open, self.said, self.checks, self.wrote = [], [], {'main': True}, []
        self.files, self.behind = ['engine/src/lib.rs'], 0

    def approve(self, **more):
        self.said.append(dict(dict(user=dict(login=drive.MAINTAINER), created_at='t', updated_at='t',
                                   performed_via_github_app=None,
                                   body='approve ' + drive.digest(self.step)), **more))

    def pull(self, number, title, **more):
        self.checks['sha'] = True
        self.open.append(dict(dict(
            number=number, title=title, state='open', draft=False, user=dict(login=drive.MAINTAINER),
            base=dict(ref='main'), changed_files=len(self.files),
            head=dict(ref='b', sha='sha', repo=dict(full_name=drive.REPO))), **more))

    def roadmap(self): return ROADMAP
    def issues(self): return copy.deepcopy(self.all)
    def pulls(self): return copy.deepcopy(self.open)
    def comments(self, number): return self.said if number == 10 else []
    def verified(self, ref): return self.checks.get(ref)

    def pages(self, path, field=None):
        return [dict(filename=f) for f in self.files]

    def call(self, path, method='GET', data=None):
        if method != 'GET':
            self.wrote.append((method, path, data))
            if path == 'issues':
                self.all.append(issue(99, data['title'], data['body']))
                return self.all[-1]
            return dict(merged=True, sha='new')
        if path.startswith('compare/'):
            return dict(behind_by=self.behind)
        kind, number = path.split('/')
        return next(i for i in (self.open if kind == 'pulls' else self.all) if i['number'] == int(number))


class DriveTest(unittest.TestCase):
    def setUp(self):
        self.hub = Fake()
        self.addCleanup(setattr, drive, 'FIRST_STEP', drive.FIRST_STEP)
        drive.FIRST_STEP = 2

    def keys(self, name):
        return [t['key'] for t in drive.decide(self.hub)[name]]

    def refused(self, text, call, *args):
        with self.assertRaisesRegex(drive.Refused, text):
            call(self.hub, *args)
        self.assertEqual(self.hub.wrote, [])

    def test_steps_leave_out_the_rules(self):
        self.assertEqual([(s['number'], s['tasks']) for s in drive.steps(ROADMAP)],
                         [(1, ['LUM-001']), (2, []), (3, [])])

    def test_plans_the_first_step_that_is_not_done(self):
        self.hub.all.remove(self.hub.step)
        what = drive.decide(self.hub)
        self.assertEqual((what['action'], what['step'], what['first_free']), ('plan', 2, 'LUM-002'))
        made = drive.propose(self.hub, 2, BODY)
        self.hub.step = self.hub.all[-1]
        self.assertEqual(made['approve_with'], 'approve ' + drive.digest(self.hub.step))
        self.assertEqual(drive.tasks(self.hub.step['body'])[-1]['spec'], 'Model: sonnet\nDo more.')

    def test_a_step_with_only_finished_tasks_can_have_more_to_come(self):
        self.hub.all[:] = [done(1, 'LUM-001 one')]
        drive.FIRST_STEP = 1
        self.assertEqual(drive.decide(self.hub)['step'], 1)
        self.hub.all.append(done(2, 'STEP-1 — Objects'))
        self.assertEqual(drive.decide(self.hub)['step'], 2)

    def test_bad_plans_are_refused(self):
        self.hub.all.remove(self.hub.step)
        self.refused('one line', drive.propose, 2, BODY.replace('haiku', 'opus'))
        self.refused('already used', drive.propose, 2, BODY.replace('LUM-002', 'LUM-001'))
        self.refused('before it', drive.propose, 2, BODY.replace('on LUM-002', 'on LUM-004'))
        self.refused('does not exist', drive.propose, 2, BODY.replace('on LUM-002', 'on LUM-077'))
        self.refused('not the one', drive.propose, 3, BODY)

    def test_only_the_maintainer_in_person_approves_this_exact_list(self):
        self.assertEqual(drive.decide(self.hub)['action'], 'wait')
        for more in (dict(performed_via_github_app=dict(slug='claude')), dict(user=dict(login='x')),
                     dict(updated_at='later'), dict(body='approve')):
            self.hub.approve(**more)
            self.assertEqual(drive.decide(self.hub)['action'], 'wait', more)
        self.hub.approve()
        self.assertEqual(drive.decide(self.hub)['action'], 'work')
        self.hub.step['body'] += '\nand more'
        self.assertEqual(drive.decide(self.hub)['action'], 'wait')

    def test_an_issue_or_pull_request_of_a_stranger_is_ignored(self):
        self.hub.step['user'] = dict(login='x')
        self.assertEqual(drive.decide(self.hub)['action'], 'plan')

    def test_order_and_parallel_work(self):
        self.hub.approve()
        self.assertEqual(self.keys('build'), ['LUM-002', 'LUM-004'])
        self.hub.all.append(done(11, 'LUM-002 First'))
        self.assertEqual(self.keys('build'), ['LUM-003', 'LUM-004'])
        self.hub.all.append(issue(12, 'LUM-003 Second'))
        self.hub.pull(13, 'LUM-003: Second')
        self.assertEqual((self.keys('finish'), self.keys('build')), (['LUM-003'], ['LUM-004']))

    def test_waits(self):
        self.hub.approve()
        self.hub.checks['main'] = False
        self.assertIn('fail', drive.decide(self.hub)['why'])
        self.hub.checks['main'] = True
        self.hub.pull(20, 'LUM-090: other work')
        self.assertIn('#20', drive.decide(self.hub)['why'])
        self.hub.open.clear()
        self.hub.step['labels'] = [dict(name=drive.BLOCKED)]
        self.assertIn(drive.BLOCKED, drive.decide(self.hub)['why'])
        self.hub.step.update(labels=[], state='closed', state_reason='not_planned')
        self.assertIn('Reopen', drive.decide(self.hub)['why'])

    def test_a_blocked_task_does_not_hold_up_the_others(self):
        self.hub.approve()
        self.hub.all.append(issue(11, 'LUM-002 First', labels=[dict(name=drive.BLOCKED)]))
        what = drive.decide(self.hub)
        self.assertEqual((what['stuck'], self.keys('build')), (['LUM-002'], ['LUM-004']))

    def test_closes_a_step_only_when_done(self):
        self.hub.approve()
        self.refused('not finished', drive.close, 2)
        self.hub.all += [done(11, 'LUM-002 a'), done(12, 'LUM-003 b'), done(13, 'LUM-004 c')]
        self.assertEqual(drive.close(self.hub, 2), dict(closed=10))

    def test_opens_a_task_once(self):
        self.refused('not approved', drive.open_task, 'LUM-002')
        self.hub.approve()
        self.refused('not done', drive.open_task, 'LUM-003')
        self.assertEqual(drive.open_task(self.hub, 'LUM-002'), dict(issue=99))
        self.assertEqual(drive.open_task(self.hub, 'LUM-002'), dict(issue=99))
        self.assertEqual(len(self.hub.wrote), 1)

    def test_merges_what_is_approved_green_and_up_to_date(self):
        self.hub.all.append(issue(11, 'LUM-002 First'))
        self.hub.pull(13, 'LUM-002: First')
        self.refused('not approved', drive.merge, 13)
        self.hub.approve()
        self.hub.behind = 1
        self.refused('up to date', drive.merge, 13)
        self.hub.behind = 0
        for state in (None, False):
            self.hub.checks['sha'] = state
            self.refused('not green', drive.merge, 13)
        self.hub.checks['sha'] = True
        self.hub.files = ['.github/workflows/test.yml']
        self.refused('maintainer has to merge', drive.merge, 13)
        self.hub.files = ['a', 'b']
        self.refused('every file', drive.merge, 13)
        self.hub.files = ['a']
        self.hub.open[0]['head']['repo'] = dict(full_name='x/lumora')
        self.refused('Not an open', drive.merge, 13)
        self.hub.open[0]['head']['repo'] = dict(full_name=drive.REPO)
        self.assertEqual(drive.merge(self.hub, 13), dict(merged=13, commit='new'))
        self.assertEqual(self.hub.wrote[0], ('PUT', 'pulls/13/merge', dict(merge_method='squash', sha='sha')))
        self.assertEqual(self.hub.wrote[1][2]['state_reason'], 'completed')


if __name__ == '__main__':
    unittest.main()
