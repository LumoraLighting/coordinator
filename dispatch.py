"""One trusted dispatcher host. GitHub reads through authenticated gh CLI."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time

REPOS = ['LumoraLighting/lumora', 'LumoraLighting/coordinator']


def fetch(repo):
    pages = subprocess.check_output(
        ['gh', 'api', '--hostname', 'github.com', '--paginate', '--slurp',
         f'repos/{repo}/issues?state=all&per_page=100'], timeout=60)
    return [dict(issue, repo=repo) for page in json.loads(pages)
            for issue in page if 'pull_request' not in issue]


def plan(issues, workers):
    tasks = {}
    for item in issues:
        match = re.match(r'^(LUM|COORD)-[0-9]+\b', item['title'])
        if not match or item['author_association'] not in ('OWNER','MEMBER','COLLABORATOR'):
            continue
        key = match.group()
        if item['repo'] != REPOS[int(key.startswith('COORD'))]:
            continue
        if key in tasks and tasks[key]['id'] != item['id']:
            raise ValueError('Ambiguous task ' + key)
        tasks[key] = item
    for key, item in tasks.items():
        labels = {l['name'] for l in item['labels']}
        if item['state'] != 'open' or item['assignees'] or 'ai-ready' not in labels:
            continue
        body = item['body'] or ''
        deps = [dep for line in body.splitlines() if line.lower().startswith('depends on')
                for dep in re.findall(r'\b(?:LUM|COORD)-[0-9]+\b', line)]
        if any(tasks.get(d, {}).get('state_reason') != 'completed'
               or tasks[d]['state'] != 'closed' for d in deps):
            continue
        targets = {l[3:] for l in labels if l.startswith('ai:')}
        yield (0 if 'urgent' in labels else 1, item['id'], key, item,
               [w for w in workers if not targets or w in targets])


def connect(path):
    db = sqlite3.connect(path, timeout=150)
    db.execute("""CREATE TABLE IF NOT EXISTS work(
        id INTEGER PRIMARY KEY, worker TEXT, status TEXT, payload TEXT, note TEXT)""")
    return db


def tick(db, workers, read=fetch):
    # Serialize the snapshot as well as reservation. Nothing is published on failed reads.
    with db:
        db.execute('BEGIN IMMEDIATE')
        issues = [i for repo in REPOS for i in read(repo)]
        candidates = list(plan(issues, workers))
        eligible = {i: (item, allowed) for _, i, _, item, allowed in candidates}
        busy = set()
        for uid, worker, status, payload in db.execute('SELECT id,worker,status,payload FROM work'):
            if status == "working":
                busy.add(worker)
            if status != 'assigned':
                continue
            item, allowed = eligible.get(uid, (None, []))
            if worker not in allowed or json.loads(payload)['updated'] != item['updated_at']:
                db.execute("UPDATE work SET status='hold' WHERE id=?", (uid,))
            else:
                busy.add(worker)
        counts = dict(db.execute('SELECT worker,count(*) FROM work GROUP BY worker'))
        # Prefer constrained jobs within each priority band.
        for _, uid, key, item, allowed in sorted(candidates, key=lambda x:(x[0],len(x[4]),x[1])):
            free = [w for w in allowed if w not in busy]
            if not free or db.execute('SELECT 1 FROM work WHERE id=?',(uid,)).fetchone():
                continue
            worker = min(free, key=lambda w: counts.get(w,0))
            data = dict(id=uid, task=key, repo=item['repo'], issue=item['number'],
                        url=item['html_url'], title=item['title'], body=item['body'],
                        updated=item['updated_at'], worker=worker)
            db.execute("INSERT INTO work VALUES(?,?,'assigned',?,'')",
                       (uid,worker,json.dumps(data)))
            busy.add(worker)


def take(db, worker):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT id,payload FROM work WHERE worker=? AND status='assigned'",
                         (worker,)).fetchone()
        if row:
            db.execute("UPDATE work SET status='working' WHERE id=?", (row[0],))
            return json.loads(row[1])


def finish(db, uid, worker, action, note):
    with db:
        if action == 'release':
            result = db.execute("DELETE FROM work WHERE id=? AND worker=? AND status IN ('hold','working','review')",
                                (uid,worker))
        else:
            result = db.execute("UPDATE work SET status='review',note=? WHERE id=? AND worker=? AND status='working'",
                                (note,uid,worker))
        if not result.rowcount:
            raise ValueError('Invalid owner or state')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['once','watch','take','run','list','review','release'])
    parser.add_argument('args',nargs='*')
    args = parser.parse_args()
    workers = os.environ.get('COORD_WORKERS','codex,claude,gemini').split(',')
    db = connect(os.environ.get('DISPATCH_DB',Path(__file__).with_name('dispatch.db')))
    while True:
        if args.action in ('watch','once','take','run'):
            try:
                tick(db,workers)
            except (subprocess.SubprocessError,OSError,ValueError,sqlite3.Error) as exc:
                if args.action not in ('watch','run'):
                    raise
                print('Dispatch suspended:',exc,flush=True)
                time.sleep(60)
                continue
        if args.action == 'watch':
            time.sleep(60)
            continue
        if args.action == 'run':
            worker, executable = args.args
            if not execute(db, worker, [str(Path(executable).resolve(strict=True))]):
                time.sleep(60)
            continue
        if args.action == 'take':
            worker, = args.args
            print(json.dumps(take(db,worker)))
        elif args.action in ('release','review'):
            uid,worker,note = args.args
            finish(db,int(uid),worker,args.action,note)
        else:
            for uid,worker,status,payload,note in db.execute('SELECT * FROM work'):
                print(json.dumps([uid,worker,status,json.loads(payload)['task'],note]))
        return


def execute(db, worker, command):
    job = take(db, worker)
    if not job:
        return False
    # Operator-configured adapter only. Issue content is never a command.
    result = subprocess.run(command, input=json.dumps(job), text=True, check=True,
                            stdout=subprocess.PIPE, timeout=3600)
    reference = result.stdout.strip()
    if not re.fullmatch(r'https://github\.com/'+re.escape(job['repo'])+r'/pull/[1-9][0-9]*',reference):
        raise ValueError('Adapter must return a PR URL. Inspect working job before release.')
    finish(db,job['id'],worker,'review',reference)
    return True


if __name__ == '__main__':
    main()
