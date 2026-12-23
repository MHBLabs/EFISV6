import sqlite3, json, re, sys, os, hashlib, html
from pathlib import Path
from datetime import datetime, timezone, timedelta
from tempfile import NamedTemporaryFile

out = Path(__file__).resolve().parents[1] 
db = sqlite3.connect(out/'EFIS.sqlite', timeout=30)
db.executescript("""CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY,utc TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources(report_id TEXT REFERENCES reports(id),url TEXT,label TEXT,PRIMARY KEY(report_id,url));
CREATE TABLE IF NOT EXISTS quotes(report_id TEXT REFERENCES reports(id),currency TEXT,ask INTEGER,bid INTEGER,PRIMARY KEY(report_id,currency));""")
links = re.compile(r'\[([^\]]+)\]\((https?://[^\s)]+)\)')
def save(utc, body):
    body = body.split('<heartbeat>')[0].strip()
    if not body: return
    key = hashlib.sha256(body.encode()).hexdigest()
    title = body.splitlines()[0].strip('# *')
    if len(title)>95: title = title[:88].rsplit(' ',1)[0]+'…'
    db.execute('INSERT OR IGNORE INTO reports VALUES(?,?,?,?)',(key,utc,title,body))
    for label,url in links.findall(body):
        db.execute('INSERT OR IGNORE INTO sources VALUES(?,?,?)',(key,url,label))
    for row in body.splitlines():
        cols = [c.strip() for c in row.strip('|').split('|')]
        code = re.search(r'\b(USD|GBP|EUR|OMR)\b',cols[0])
        if code and len(cols)>2 and all(re.fullmatch(r'[\d٬,]+',v) for v in cols[1:3]):
            a,b = (int(re.sub('[٬,]','',v)) for v in cols[1:3])
            db.execute('INSERT OR IGNORE INTO quotes VALUES(?,?,?,?)',(key,code[1],a,b))
if len(sys.argv)>1:
    d=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
    save(d['utc'],d['body'])
def inline(s):
    s=html.escape(s)
    s=links.sub(r'<a href="\2" target="_blank" rel="noopener">\1</a>',s)
    return re.sub(r'\*\*(.+?)\*\*',r'<strong>\1</strong>',s)
def render(body):
    parts=[]; table=False
    for line in body.splitlines()+['']:
        if line.startswith('|'):
            if not table: parts.append('<div class="scroll"><table>'); table=True; tag='th'
            else: tag='td'
            if re.fullmatch(r'[| :\-]+',line): continue
            parts.append('<tr>'+''.join(f'<{tag}>{inline(v.strip())}</{tag}>' for v in line.strip('|').split('|'))+'</tr>')
        else:
            if table: parts.append('</table></div>'); table=False
            if line.strip():
                tag='h3' if line.startswith('#') else 'p'
                parts.append(f'<{tag}>{inline(line.lstrip("# "))}</{tag}>')
    return ''.join(parts)
reports=[]; quotes=[]
for key,utc,title,body in db.execute('SELECT * FROM reports ORDER BY utc DESC'):
    t=datetime.fromisoformat(utc.replace('Z','+00:00')).astimezone(timezone(timedelta(hours=3,minutes=30))).strftime('%Y-%m-%d %H:%M')
    reports.append(dict(t=t,title=title,body=render(body),sources=list(db.execute('SELECT label,url FROM sources WHERE report_id=?',(key,)))))
    quotes.extend([dict(t=t,c=c,a=a,b=b) for c,a,b in db.execute('SELECT currency,ask,bid FROM quotes WHERE report_id=?',(key,))])
page=Path(__file__).with_name('dashboard.template').read_text(encoding='utf8').replace('DATA_JSON',json.dumps([reports,quotes],ensure_ascii=False).replace('<','\\u003c'))
db.commit()
with NamedTemporaryFile('w',encoding='utf8',dir=out,delete=False) as f: f.write(page)
os.replace(f.name,out/'index.html')
print(len(reports),len(quotes),db.execute('pragma integrity_check').fetchone()[0])
