import copy
import unittest

import drive

SHA = 'a' * 40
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
        self.patch, self.judged = '@@ -1,2 +1,3 @@ fn a()\n+x', {}

    def approve(self, **more):
        self.said.append(dict(dict(user=dict(login=drive.MAINTAINER), created_at='t', updated_at='t',
                                   performed_via_github_app=None,
                                   body='approve ' + drive.digest(self.step)), **more))

    def judge(self, number, word='pass', app='claude', **more):
        """As `verdict` leaves it on GitHub."""
        app = app and dict(slug=app)
        body = f'Critic: {word} {SHA} {drive.shape(self.pages("files"))}\n\nTried it.'
        self.judged.setdefault(number, []).append(dict(dict(
            user=dict(login=drive.MAINTAINER), created_at='t', updated_at='t',
            performed_via_github_app=app, body=body), **more))

    def pull(self, number, title, **more):
        self.checks[SHA] = True
        self.open.append(dict(dict(
            number=number, title=title, state='open', draft=False, user=dict(login=drive.MAINTAINER),
            base=dict(ref='main'), changed_files=len(self.files),
            head=dict(ref='b', sha=SHA, repo=dict(full_name=drive.REPO))), **more))

    def roadmap(self): return ROADMAP
    def issues(self): return copy.deepcopy(self.all)
    def pulls(self): return copy.deepcopy(self.open)
    def comments(self, number): return self.said if number == 10 else self.judged.get(number, [])
    def verified(self, ref): return self.checks.get(ref)

    def pages(self, path, field=None):
        return [dict(filename=f, status='modified', patch=self.patch, sha='blob') for f in self.files]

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

    def test_work_that_is_there_waits_for_what_it_depends_on(self):
        self.hub.approve()
        self.hub.pull(20, 'LUM-002 First', draft=True)
        self.hub.pull(21, 'LUM-003 Second')
        found = drive.decide(self.hub)
        self.assertEqual([(f['key'], f['draft']) for f in found['finish']], [('LUM-002', True)])
        self.assertEqual([b['key'] for b in found['build']], ['LUM-004'])
        self.hub.all.append(done(2, 'LUM-002 First'))
        self.assertEqual(self.keys('finish'), ['LUM-003'])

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
        self.refused('critic has not passed', drive.merge, 13)
        self.hub.judge(13)
        self.hub.behind = 1
        self.refused('up to date', drive.merge, 13)
        self.hub.behind = 0
        for state in (None, False):
            self.hub.checks[SHA] = state
            self.refused('not green', drive.merge, 13)
        self.hub.checks[SHA] = True
        self.hub.files = ['.github/workflows/test.yml']
        self.hub.judge(13)
        self.refused('maintainer has to merge', drive.merge, 13)
        self.hub.files = ['a', 'b']
        self.refused('every file', drive.merge, 13)
        self.hub.files = ['a']
        self.hub.judge(13)
        self.hub.open[0]['head']['repo'] = dict(full_name='x/lumora')
        self.refused('Not an open', drive.merge, 13)
        self.hub.open[0]['head']['repo'] = dict(full_name=drive.REPO)
        self.assertEqual(drive.merge(self.hub, 13), dict(merged=13, commit='new'))
        self.assertEqual(self.hub.wrote[0], ('PUT', 'pulls/13/merge', dict(merge_method='squash', sha=SHA)))
        self.assertEqual(self.hub.wrote[1][2]['state_reason'], 'completed')


class CriticTest(unittest.TestCase):
    refused, setUp = DriveTest.refused, DriveTest.setUp

    def ready(self):
        self.hub.approve()
        self.hub.all.append(issue(11, 'LUM-002 First'))
        self.hub.pull(13, 'LUM-002: First')

    def state(self):
        entry = drive.decide(self.hub)['finish'][0]
        return entry['critic'], entry['rounds']

    def test_only_a_pass_of_the_change_as_it_is_counts(self):
        self.ready()
        self.assertEqual(self.state(), ('none', 0))
        self.hub.judge(13)
        self.assertEqual(self.state(), ('pass', 0))
        # Main came in: other lines above it, and another commit.
        self.hub.patch = '@@ -9,2 +9,3 @@ fn b()\n+x'
        self.assertEqual(self.state(), ('pass', 0))
        for name, value in (('patch', '@@ -9,2 +9,3 @@ fn b()\n+y'), ('patch', None),
                            ('files', ['engine/src/lib.rs', 'b'])):
            was = getattr(self.hub, name)
            setattr(self.hub, name, value)
            self.hub.open[0]['changed_files'] = len(self.hub.files)
            self.assertEqual(self.state(), ('none', 0), value)
            self.refused('as it is now', drive.merge, 13)
            setattr(self.hub, name, was)

    def test_the_last_word_counts(self):
        self.ready()
        self.hub.judge(13)
        self.hub.judge(13, 'changes')
        self.assertEqual(self.state(), ('changes', 1))
        self.refused('asked for changes', drive.merge, 13)
        self.hub.judge(13)
        self.assertEqual(self.state(), ('pass', 1))

    def test_who_can_be_the_critic(self):
        self.ready()
        for more in (dict(app='chatgpt-codex-connector'), dict(user=dict(login='x')),
                     dict(updated_at='later'), dict(body='It is a pass')):
            self.hub.judge(13, **more)
            self.assertEqual(self.state(), ('none', 0), more)
        self.hub.judge(13, app=None)  # the maintainer in person
        self.assertEqual(self.state(), ('pass', 0))

    def test_a_verdict_is_kept_as_it_is_read(self):
        self.ready()
        for args, why in (((13, 'b' * 40, 'pass', 'x'), 'not what is there'),
                          ((13, SHA, 'pass', ' \n'), 'Say what')):
            self.refused(why, drive.verdict, *args)
        for rounds, then in ((1, 'fix'), (2, 'fix'), (3, 'fix'), (4, 'fix'), (5, 'block')):
            what = drive.verdict(self.hub, 13, SHA, 'changes', 'It breaks.')
            self.assertEqual((what['rounds'], what['then']), (rounds, then))
            path, data = self.hub.wrote[-1][1:]
            self.assertEqual(path, 'issues/13/comments')
            self.hub.judge(13, body=data['body'])
            self.assertEqual(self.state(), ('changes', rounds))
        self.assertEqual(drive.verdict(self.hub, 13, SHA, 'pass', 'Good.')['then'], 'merge')

    def test_what_the_critic_is_given(self):
        self.ready()
        self.hub.judge(13, 'changes')
        what = drive.critic(self.hub, 13)
        self.assertEqual((what['sha'], what['files'], what['spec']),
                         (SHA, ['engine/src/lib.rs'], 'Model: haiku\nDo this.'))
        self.assertIn('Tried it.', what['earlier'][0])
        self.assertEqual(self.hub.wrote, [])


class CodexTest(unittest.TestCase):
    def setUp(self):
        self.hub = Fake()
        self.list = issue(drive.CODEX, 'Step 15: pixels', '### P1 Finish\nDo this.\n\n'
                          '### P10 Cells\nDo that.\n' + drive.FOOTER)
        self.hub.all.append(self.list)
        self.said = []
        self.hub.comments = lambda number: (self.said if number == drive.CODEX
                                            else self.hub.judged.get(number, []))
        self.add(30, 'Step 15: P1 Finish')

    def add(self, number, title, ref='codex/a', **more):
        self.hub.pull(number, title, labels=[], **more)
        self.hub.open[-1]['head']['ref'] = ref

    def approve(self, **more):
        self.said.append(dict(dict(user=dict(login=drive.MAINTAINER), created_at='t', updated_at='t',
                                   performed_via_github_app=None,
                                   body='approve ' + drive.digest(self.list)), **more))

    def refused(self, text, number=30, sha=SHA):
        with self.assertRaisesRegex(drive.Refused, text):
            drive.merge_codex(self.hub, number, sha)
        self.assertEqual(self.hub.wrote, [])

    def test_lists_what_can_be_reviewed(self):
        self.assertIn('not approved', drive.codex(self.hub)['codex'][0]['not_ready'])
        self.approve()
        self.add(31, 'Step 15: P10 Cells', draft=True)
        self.add(32, 'Step 15: no task')
        self.add(33, 'Step 15: P1 Finish', ref='claude/a')
        self.add(34, 'Step 15: P1 Finish', user=dict(login='x'))
        self.add(35, 'Step 15: P1 Finish', base=dict(ref='codex/b'))
        found = drive.codex(self.hub)['codex']
        self.assertEqual([f['pull'] for f in found], [30, 31, 32, 35])
        self.assertIn('codex/b', found[3]['not_ready'])
        self.assertEqual((found[0]['spec'], found[0]['verified']), ('P1 Finish\nDo this.', True))
        self.assertIn('draft', found[1]['not_ready'])
        self.assertIn('title', found[2]['not_ready'])
        self.assertEqual(self.hub.wrote, [])

    def test_merges_only_what_was_reviewed_and_approved(self):
        self.refused('not approved')
        self.approve(performed_via_github_app=dict(slug='codex'))
        self.refused('not approved')
        self.approve()
        self.refused('What was reviewed', sha='old')
        self.refused('critic has not passed')
        self.hub.judge(30, app='chatgpt-codex-connector')
        self.refused('critic has not passed')
        self.hub.judge(30)
        self.assertEqual(drive.codex(self.hub)['codex'][0]['critic'], 'pass')
        self.assertEqual(drive.critic(self.hub, 30)['spec'], 'P1 Finish\nDo this.')
        self.assertEqual(drive.merge_codex(self.hub, 30, SHA), dict(merged=30, commit='new'))
        self.assertEqual(self.hub.wrote,
                         [('PUT', 'pulls/30/merge', dict(merge_method='squash', sha=SHA))])

    def test_the_rules_for_merging_hold_for_codex_too(self):
        self.approve()
        self.hub.files = ['.github/workflows/test.yml']
        self.refused('maintainer has to merge')
        self.hub.files = ['a']
        self.hub.judge(30)
        self.hub.behind = 1
        self.refused('up to date')
        self.hub.behind = 0
        self.hub.checks[SHA] = False
        self.refused('not green')
        self.hub.checks[SHA] = True
        pull = self.hub.open[0]
        for field, value, why in (('draft', True, 'Not an open'), ('user', dict(login='x'), 'Not an open'),
                                  ('labels', [dict(name=drive.BLOCKED)], 'label'),
                                  ('title', 'Step 15: P2 Other', 'not one task'),
                                  ('title', 'LUM-002: First', 'not in a step that Codex')):
            was, pull[field] = pull[field], value
            self.refused(why)
            pull[field] = was
        self.list['labels'] = [dict(name=drive.BLOCKED)]
        self.refused('not open')

    def step(self):
        """Codex builds step 2, and its list is approved."""
        self.addCleanup(setattr, drive, 'FIRST_STEP', drive.FIRST_STEP)
        self.addCleanup(setattr, drive, 'CODEX_STEPS', drive.CODEX_STEPS)
        drive.FIRST_STEP, drive.CODEX_STEPS = 2, (2,)
        self.hub.approve()
        self.hub.comments = lambda number: (self.hub.said if number == 10
                                            else self.hub.judged.get(number, []))
        self.hub.open.clear()
        self.add(40, 'LUM-002 First')

    def test_a_step_of_codex_is_not_built_by_the_coordinator(self):
        self.step()
        found = drive.decide(self.hub)
        self.assertEqual((found['action'], found['left']), ('wait', ['LUM-002', 'LUM-003', 'LUM-004']))
        self.hub.all += [done(n, f'LUM-00{n} x') for n in (2, 3, 4)]
        self.assertEqual(drive.decide(self.hub)['action'], 'close')

    def test_a_task_of_a_step_is_reviewed_and_merged_for_codex(self):
        self.step()
        self.add(41, 'LUM-003 Second')
        self.add(42, 'LUM-009 Other')
        found = drive.codex(self.hub)['codex']
        self.assertIn('Do this.', found[0]['spec'])
        self.assertIn('depends on work', found[1]['not_ready'])
        self.assertIn('not in a step', found[2]['not_ready'])
        self.refused('critic has not passed', 40)
        self.hub.judge(40)
        drive.merge_codex(self.hub, 40, SHA)
        self.assertEqual([w[:2] for w in self.hub.wrote], [
            ('PUT', 'pulls/40/merge'), ('POST', 'issues'), ('PATCH', 'issues/99')])
        self.assertEqual(self.hub.wrote[-1][2], dict(state='closed', state_reason='completed'))

    def test_a_step_of_codex_needs_the_approval_and_can_be_stopped(self):
        self.step()
        self.hub.judge(40)
        self.hub.step['labels'] = [dict(name=drive.BLOCKED)]
        self.refused('No step is open', 40)
        self.hub.step['labels'] = []
        self.hub.said.clear()
        self.refused('not approved', 40)

    def test_a_step_of_the_coordinator_is_not_for_codex(self):
        self.step()
        self.hub.judge(40)
        drive.CODEX_STEPS = (3,)
        self.refused('not in a step that Codex builds', 40)

    def test_codex_builds_a_later_step_beside_the_coordinator(self):
        self.step()
        drive.CODEX_STEPS = (3,)
        later = issue(50, 'STEP-3 — Space', '### LUM-020 Later\nModel: sonnet\nDo it.\n\n'
                      '### LUM-021 Last\nModel: sonnet\nDepends on LUM-020\nDo more.\n')
        self.hub.all.append(later)
        said = []
        was = self.hub.comments
        self.hub.comments = lambda number: said if number == 50 else was(number)
        self.hub.open.clear()
        self.add(45, 'LUM-020 Later')
        self.add(46, 'LUM-021 Last')
        self.add(47, 'LUM-020 Later', ref='claude/a')
        self.refused('not approved', 45)
        said.append(dict(user=dict(login=drive.MAINTAINER), created_at='t', updated_at='t',
                         performed_via_github_app=None, body='approve ' + drive.digest(later)))
        self.assertEqual(drive.critic(self.hub, 45)['spec'], 'Model: sonnet\nDo it.')
        self.refused('critic has not passed', 45)
        self.hub.judge(45)
        self.hub.judge(46)
        self.refused('depends on work', 46)
        self.refused('Not a pull request of Codex', 47)
        later['labels'] = [dict(name=drive.BLOCKED)]
        self.refused('No step is open', 45)
        later['labels'] = []
        drive.merge_codex(self.hub, 45, SHA)
        self.assertEqual([w[:2] for w in self.hub.wrote], [
            ('PUT', 'pulls/45/merge'), ('POST', 'issues'), ('PATCH', 'issues/99')])
        self.assertIn('Part of #50', self.hub.wrote[1][2]['body'])

    def test_the_critic_reads_what_codex_began_for_the_coordinator(self):
        self.step()
        drive.CODEX_STEPS = (3,)
        self.assertIn('Do this.', drive.critic(self.hub, 40)['spec'])

    def test_early_work_of_codex_does_not_stop_the_step_before(self):
        self.step()
        drive.CODEX_STEPS = (3,)
        self.hub.open.clear()
        self.add(43, 'LUM-020 Later')
        self.assertEqual(drive.decide(self.hub)['action'], 'work')
        self.add(44, 'LUM-020 Later', ref='claude/a')
        self.assertIn('#44', drive.decide(self.hub)['why'])

    def test_codex_cannot_merge_as_a_task_of_the_step(self):
        self.approve()
        with self.assertRaisesRegex(drive.Refused, 'begin with a task'):
            drive.merge(self.hub, 30)


if __name__ == '__main__':
    unittest.main()
