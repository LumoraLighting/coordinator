import unittest
import dispatch as d
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor


def issue(i, *tags, body=''):
    return dict(id=i,title=f'LUM-{i:03} test',repo=d.REPOS[0],number=i,
                author_association='MEMBER',state='open',assignees=[],body=body,
                updated_at='now',html_url='test',labels=[dict(name=t) for t in tags])


class Dispatch(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=temp.name+'/test.db'
        self.db=d.connect(self.path)
        self.addCleanup(self.db.close)
        self.items=[issue(1,'ai-ready','ai:claude'),issue(2,'ai-ready'),issue(3),
                    issue(4,'ai-ready',body='Depends on LUM-001 and LUM-002.')]
        self.sync()

    def sync(self):
        d.tick(self.db,['codex','claude','gemini'],lambda repo:self.items if repo==d.REPOS[0] else [])

    def test_routing(self):
        self.assertIsNone(d.take(self.db,'gemini'))
        self.assertEqual(d.take(self.db,'claude')['id'],1)
        self.assertEqual(d.take(self.db,'codex')['id'],2)
        self.sync()
        self.assertIsNone(d.take(self.db,'codex'))
        with self.assertRaises(ValueError):
            d.finish(self.db,2,'claude','review','PR')

    def test_race(self):
        def read(_):
            db=d.connect(self.path)
            try:
                return d.take(db,'codex')
            finally:
                db.close()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(bool(x) for x in pool.map(read,range(2))),1)

    def test_outage_and_change(self):
        with self.assertRaises(OSError):
            d.tick(self.db,['codex'],lambda r: (_ for _ in ()).throw(OSError()))
        self.items[1]['assignees']=['human']
        self.sync()
        self.assertIsNone(d.take(self.db,'codex'))

    def test_dependencies(self):
        for i in self.items[:2]:
            i.update(state='closed',state_reason='completed')
        self.sync()
        self.assertEqual(d.take(self.db,'gemini')['id'],4)

    def test_adapter(self):
        import sys
        command=[sys.executable,'-c','import json,sys; assert json.load(sys.stdin)["id"]==2; print("https://github.com/LumoraLighting/lumora/pull/42")']
        self.assertTrue(d.execute(self.db,'codex',command))
        self.assertEqual(self.db.execute('select status from work where id=2').fetchone()[0],'review')
