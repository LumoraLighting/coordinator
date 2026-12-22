"""Local work queue. Run one copy on the coordinator host."""
import sqlite3,sys,json,html,os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
db=sqlite3.connect(os.getenv('COORD_DB',Path(__file__).with_name('queue.db')),timeout=10)
db.row_factory=sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,title TEXT,state TEXT DEFAULT 'Ready',owner TEXT DEFAULT '',dep TEXT,priority INTEGER);
CREATE TABLE IF NOT EXISTS log(seq INTEGER PRIMARY KEY,stamp TEXT DEFAULT CURRENT_TIMESTAMP,id TEXT,actor TEXT,event TEXT,note TEXT);
""")
def add(key,title,dep='',priority=10):
    if dep and not db.execute('select 1 from jobs where id=?',(dep,)).fetchone(): raise SystemExit('Unknown dependency')
    db.execute('insert into jobs(id,title,dep,priority) values(?,?,?,?)',(key,title,dep,int(priority)))
def rows():
    return [dict(r) for r in db.execute("""select j.*,case when j.dep!='' and d.state!='Merged' and j.state='Ready' then 'Blocked' else j.state end as status from jobs j left join jobs d on d.id=j.dep order by j.priority,j.id""")]
def board():
    cards=''
    data=rows()
    for state,color in zip(['Ready','Working','Review','Blocked','Merged'],['#80ddc1','#88baff','#ffd287','#b7a3f6','#b6c4cd']):
        cards+=f'<section><h3 style="color:{color}">{state} · {sum(j["status"]==state for j in data)}</h3>'
        for j in data:
            if j['status']!=state:continue
            notes=db.execute('select stamp,actor,event,note from log where id=? order by seq desc',(j['id'],))
            history=''.join('<p>'+html.escape(' · '.join(r))+'</p>' for r in notes)
            key,title,owner,dep=map(html.escape,[j[k] for k in ('id','title','owner','dep')])
            cards+=f'<article><small>{key}</small><h4>{title}</h4>{owner or ("Needs "+dep if state=="Blocked" else "Available")}<details><summary>History</summary>{history}</details></article>'
        cards+='</section>'
    return """<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=30><title>Coordinator</title>
<style>body{background:#10141c;color:#edf2fa;font:15px system-ui;margin:4%}main{display:grid;grid-template-columns:repeat(5,minmax(190px,1fr));gap:16px}article{background:#1d2532;border:1px solid #303c4e;border-radius:12px;padding:16px;margin-bottom:12px;overflow-wrap:anywhere}small,details{color:#acbbce}details{font-size:13px;margin-top:12px}summary{cursor:pointer}h4{margin:10px 0 20px}</style>
<small>LOCAL WORK QUEUE / 01</small><h1>Coordinator</h1><main>"""+cards+'</main>'
class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(board().encode())
def main(cmd='list',*args):
    if cmd=='serve': return __import__('http.server',fromlist=['HTTPServer']).HTTPServer(('127.0.0.1',8765),Page).serve_forever()
    if cmd=='list':return print(json.dumps(rows(),indent=2))
    if cmd=='history':return print(json.dumps([dict(x) for x in db.execute('select * from log where id=? order by seq',(args[0],))],indent=2))
    with db:
        db.execute('BEGIN IMMEDIATE')
        if cmd=='add':return add(*args)
        if cmd=='init':
            for key,title,dep in [('LUM-001','Define stable fixture IDs and typed values',''),('LUM-002','Map fixture channels to a virtual universe','LUM-001'),('LUM-003','Create a deterministic offline DMX test vector',''),('LUM-004','Validate patch against the test vector','LUM-002'),('COORD-001','Connect the queue to GitHub Issues','')]:
                if not db.execute('select 1 from jobs where id=?',(key,)).fetchone():add(key,title,dep)
            return
        actor,key,*rest=args
        if not actor.strip():raise SystemExit('Missing actor')
        note=' '.join(rest)
        task=next((x for x in rows() if (x['id']==key if cmd!='next' else x['id'].startswith(key+'-') and x['status']=='Ready')),None)
        if not task:raise SystemExit('No matching task')
        key=task['id']
        before,after={'claim':('Ready','Working'),'next':('Ready','Working'),'handover':('Working','Ready'),'review':('Working','Review'),'rework':('Review','Working'),'merged':('Review','Merged')}[cmd]
        if task['status']!=before or (before=='Working' and task['owner']!=actor):raise SystemExit('Wrong state or owner')
        if before!='Ready' and not note.strip():raise SystemExit('Provide a handover, review or merge reference')
        owner=actor if before=='Ready' else ('' if after=='Ready' else task['owner'])
        db.execute('update jobs set state=?,owner=? where id=?',(after,owner,key))
        db.execute('insert into log(id,actor,event,note) values(?,?,?,?)',(key,actor,cmd,note))
        print(key,after,owner)
        if before=='Ready':main('history',key)
if __name__=='__main__':main(*sys.argv[1:])
