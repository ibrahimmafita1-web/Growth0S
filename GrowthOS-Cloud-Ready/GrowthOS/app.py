import sqlite3, json, hashlib, hmac, secrets, time, os, csv, io, re
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from http.cookies import SimpleCookie
from pathlib import Path
from datetime import datetime, timedelta, timezone
ROOT=Path(__file__).resolve().parent
DB=ROOT/'growthos.db'
DATABASE_URL=os.getenv('DATABASE_URL','').strip()
# Cloud deployments must never silently fall back to a local database.
if os.getenv('GROWTHOS_CLOUD','').lower() in ('1','true','yes') and not DATABASE_URL:
 raise RuntimeError('Cloud mode requires DATABASE_URL. Configure it in your hosting environment.')
# Optional managed PostgreSQL; local SQLite remains the default.
class Row(dict):
 def __getitem__(self,k):
  return list(self.values())[k] if isinstance(k,int) else super().__getitem__(k)
class PG:
 def __init__(self):
  import psycopg
  from psycopg.rows import dict_row
  self.c=psycopg.connect(DATABASE_URL,row_factory=dict_row)
 def __enter__(self): return self
 def __exit__(self,*a): return self.c.__exit__(*a)
 def commit(self): self.c.commit()
 def execute(self,sql,args=()):
  sql=sql.replace('?', '%s')
  if 'INSERT OR IGNORE' in sql: sql=sql.replace('INSERT OR IGNORE','INSERT')+' ON CONFLICT DO NOTHING'
  if 'INSERT OR REPLACE INTO recovery' in sql: sql=sql.replace('INSERT OR REPLACE','INSERT')+' ON CONFLICT(user_id) DO UPDATE SET digest=EXCLUDED.digest'
  if sql.startswith('INSERT INTO records('): sql+=' RETURNING id'
  return Cursor(self.c.execute(sql,args))
 def executescript(self,sql):
  sql=sql.replace('INTEGER PRIMARY KEY','BIGSERIAL PRIMARY KEY').replace('user_id INTEGER','user_id BIGINT').replace('expires INTEGER','expires BIGINT')
  for stmt in sql.split(';'):
   if stmt.strip(): self.c.execute(stmt)
class Cursor:
 def __init__(self,c): self.c=c
 def fetchone(self):
  r=self.c.fetchone(); return Row(r) if r else None
 def __iter__(self): return (Row(r) for r in self.c)
 @property
 def lastrowid(self): return self.c.fetchone()['id']
# Tanzania uses UTC+03:00 year-round; no external tzdata required.
TZ=timezone(timedelta(hours=3), 'EAT')
def now(): return datetime.now(TZ)
def db():
 if DATABASE_URL: return PG()
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
def init():
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,name TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),expires INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),kind TEXT NOT NULL,data TEXT NOT NULL,created TEXT NOT NULL,updated TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS record_owner ON records(user_id,kind);
 CREATE TABLE IF NOT EXISTS rewards(user_id INTEGER NOT NULL REFERENCES users(id),source TEXT NOT NULL,xp INTEGER NOT NULL,PRIMARY KEY(user_id,source));
 CREATE TABLE IF NOT EXISTS recovery(user_id INTEGER PRIMARY KEY REFERENCES users(id), digest TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS dismissed(user_id INTEGER NOT NULL REFERENCES users(id),key TEXT NOT NULL,PRIMARY KEY(user_id,key));''')
def password(p,salt=None):
 salt=salt or secrets.token_hex(16); return salt+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),salt.encode(),600000).hex()
def verify(p,stored): return hmac.compare_digest(password(p,stored.split(':')[0]),stored)
KINDS=['income','expense','account','transfer','budget','saving','contribution','credit','debt','repayment','investment','trade','asset','liability','snapshot','task','habit','habitlog','goal','milestone','course','skill','study','event','reminder','journal','review','settings','reconciliation']
# All monetary values are stored as integer hundredths of TZS.
def money(v):
 from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
 try:
  n=Decimal(str(v or 0)); assert n.is_finite() and abs(n)<Decimal('1000000000000'); return int((n*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
 except Exception: raise ValueError('Invalid monetary amount')
def amount(d): return money(d.get('amount',0))
def date(d): return d.get('date') or now().date().isoformat()
def records(c,u):
 return [dict(id=r['id'],kind=r['kind'],**json.loads(r['data'])) for r in c.execute('SELECT * FROM records WHERE user_id=? ORDER BY id',(u,))]
def xp(c,u,source,n): c.execute('INSERT OR IGNORE INTO rewards VALUES(?,?,?)',(u,source,n))
def rewards(c,u,kind,id,d):
 if kind=='task' and d.get('status')=='Completed': xp(c,u,'task:'+str(id),20 if d.get('priority') in ['High','Urgent'] else 10)
 if kind=='habitlog' and d.get('status') in ['Full','Minimum']: xp(c,u,'habit:'+str(d.get('habit'))+':'+date(d),5)
 if kind=='study': xp(c,u,'study:'+str(id),15)
 if kind=='milestone' and d.get('status')=='Completed': xp(c,u,'milestone:'+str(id),30)
 if kind=='goal' and d.get('status')=='Completed': xp(c,u,'goal:'+str(id),100)
 if kind=='review': xp(c,u,'review:'+date(d)[:7]+':'+str(d.get('week','')),25)
def validate(k,d,rs):
 if k not in KINDS or not isinstance(d,dict): raise ValueError('Invalid record')
 if any(x in d for x in ['id','kind','user_id']): raise ValueError('Reserved field')
 if len(json.dumps(d))>30000: raise ValueError('Record too large')
 if not str(d.get('name','')).strip(): raise ValueError('Name is required')
 for f in ['amount','target','current','price','quantity','fee','hours','value']:
  if f in d and d[f]!='':
   if f in ['hours','quantity','current','target']:
    from decimal import Decimal
    n=Decimal(str(d[f]));
    if not n.is_finite() or n<0 or n>1000000000000: raise ValueError('Invalid '+f)
   else: money(d[f])
 if k in ['income','expense','transfer','contribution','credit','debt','repayment','trade'] and amount(d)<0: raise ValueError('Amount must be nonnegative')
 if k=='reconciliation':
  if not any(r['kind']=='account' and str(r['id'])==str(d.get('parent')) for r in rs): raise ValueError('Account required')
  money(d.get('adjustment',0))
 if k=='repayment':
  parent=next((r for r in rs if r['id']==int(d.get('parent') or 0) and r['kind'] in ['credit','debt']),None)
  if not parent: raise ValueError('Select an existing credit or debt record ID')
  paid=sum(amount(r) for r in rs if r['kind']=='repayment' and str(r.get('parent'))==str(parent['id']))
  if paid+amount(d)>amount(parent): raise ValueError('Repayment exceeds outstanding balance')
 for f in ['date','due','start','end']:
  if d.get(f): datetime.strptime(d[f],'%Y-%m-%d')
 return d
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args): pass
 def send(self,status,obj,headers=None):
  b=json.dumps(obj).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b)))
  for k,v in (headers or {}).items(): self.send_header(k,v)
  self.end_headers(); self.wfile.write(b)
 def user(self,c):
  cookie=SimpleCookie(); cookie.load(self.headers.get('Cookie','')); t=cookie.get('growth_session');
  if not t:return None
  return c.execute('SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token=? AND expires>?',(t.value,int(time.time()))).fetchone()
 def do_GET(self):
  path=urlparse(self.path).path
  if not path.startswith('/api/'):
   name={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/manifest.json':'manifest.json','/sw.js':'sw.js','/icon.svg':'icon.svg'}.get(path)
   if not name:return self.send(404,{'error':'Not found'})
   p=ROOT/'static'/name
   if not p.exists():return self.send(404,{'error':'Not found'})
   b=p.read_bytes(); self.send_response(200); self.send_header('Content-Type',{'html':'text/html','js':'text/javascript','css':'text/css','json':'application/json','svg':'image/svg+xml'}[name.split('.')[-1]]); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b); return
  with db() as c:
   u=self.user(c)
   if path=='/api/me': return self.send(200,{'user':dict(id=u['id'],name=u['name'],email=u['email']) if u else None})
   if not u:return self.send(401,{'error':'Login required'})
   if path=='/api/data':return self.send(200,{'records':records(c,u['id']),'xp':c.execute('SELECT COALESCE(SUM(xp),0) FROM rewards WHERE user_id=?',(u['id'],)).fetchone()[0],'dismissed':[r[0] for r in c.execute('SELECT key FROM dismissed WHERE user_id=?',(u['id'],))],'today':now().date().isoformat()})
   return self.send(404,{'error':'Not found'})
 def do_POST(self):
  try:
   origin=self.headers.get('Origin'); host=self.headers.get('Host');
   if origin and urlparse(origin).netloc!=host: return self.send(403,{'error':'Invalid origin'})
   size=int(self.headers.get('Content-Length',0));
   if size>50000: return self.send(413,{'error':'Request too large'})
   d=json.loads(self.rfile.read(size) or b'{}'); path=urlparse(self.path).path
   with db() as c:
    if path=='/api/reset':
     email=str(d.get('email','')).strip().lower(); code=str(d.get('code','')); p=str(d.get('password',''))
     if len(p)<8: raise ValueError('Password must be at least 8 characters')
     row=c.execute('SELECT users.id,recovery.digest FROM users JOIN recovery ON users.id=recovery.user_id WHERE email=?',(email,)).fetchone()
     if not row or not hmac.compare_digest(hashlib.sha256(code.encode()).hexdigest(),row['digest']): return self.send(400,{'error':'Invalid email or recovery code'})
     c.execute('UPDATE users SET password=? WHERE id=?',(password(p),row['id'])); c.execute('DELETE FROM sessions WHERE user_id=?',(row['id'],)); c.execute('DELETE FROM recovery WHERE user_id=?',(row['id'],)); c.commit(); return self.send(200,{'ok':True})
    if path in ['/api/register','/api/login']:
     email=str(d.get('email','')).strip().lower(); p=str(d.get('password',''))
     if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(p)<8: raise ValueError('Valid email and password of at least 8 characters required')
     if path.endswith('register'):
      c.execute('INSERT INTO users(email,password,name) VALUES(?,?,?)',(email,password(p),str(d.get('name') or email.split('@')[0])[:100])); u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
     else:
      u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
      if not u or not verify(p,u['password']):return self.send(401,{'error':'Invalid login'})
     token=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES(?,?,?)',(token,u['id'],int(time.time())+30*86400)); c.commit()
     return self.send(200,{'ok':True},{'Set-Cookie':'growth_session='+token+'; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000'+('; Secure' if os.getenv('GROWTHOS_HTTPS')=='1' else '')})
    u=self.user(c)
    if not u:return self.send(401,{'error':'Login required'})
    uid=u['id']
    if path=='/api/recovery':
     code=secrets.token_urlsafe(24); c.execute('INSERT OR REPLACE INTO recovery VALUES(?,?)',(uid,hashlib.sha256(code.encode()).hexdigest())); c.commit(); return self.send(200,{'code':code})
    if path=='/api/logout':
     cookie=SimpleCookie(); cookie.load(self.headers.get('Cookie','')); c.execute('DELETE FROM sessions WHERE token=?',(cookie['growth_session'].value,)); c.commit(); return self.send(200,{'ok':True},{'Set-Cookie':'growth_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict'})
    if path=='/api/dismiss':
     c.execute('INSERT OR IGNORE INTO dismissed VALUES(?,?)',(uid,str(d.get('key',''))[:200])); c.commit(); return self.send(200,{'ok':True})
    if path=='/api/record':
     kind=d.get('kind'); rid=d.get('id'); data=d.get('data',{}); rs=records(c,uid)
     if rid:
      old=next((r for r in rs if r['id']==int(rid) and r['kind']==kind),None)
      if not old: raise ValueError('Record not found')
      rs=[r for r in rs if r['id']!=int(rid)]
     validate(kind,data,rs)
     if rid and kind in ['credit','debt'] and sum(amount(r) for r in rs if r['kind']=='repayment' and str(r.get('parent'))==str(rid))>amount(data): raise ValueError('Amount is below existing repayments')
     stamp=now().isoformat()
     if rid: c.execute('UPDATE records SET data=?,updated=? WHERE id=? AND user_id=?',(json.dumps(data),stamp,rid,uid))
     else: rid=c.execute('INSERT INTO records(user_id,kind,data,created,updated) VALUES(?,?,?,?,?)',(uid,kind,json.dumps(data),stamp,stamp)).lastrowid
     rewards(c,uid,kind,rid,data); c.commit(); return self.send(200,{'ok':True,'id':rid})
    if path=='/api/delete':
     rid=int(d['id']); rs=records(c,uid)
     if any(r['kind']=='repayment' and str(r.get('parent'))==str(rid) for r in rs): raise ValueError('Delete related repayments first')
     c.execute('DELETE FROM records WHERE id=? AND user_id=?',(rid,uid)); c.commit(); return self.send(200,{'ok':True})
    return self.send(404,{'error':'Not found'})
  except (ValueError,KeyError,TypeError,sqlite3.IntegrityError,ArithmeticError) as e: return self.send(400,{'error':str(e)})
  except Exception: return self.send(500,{'error':'Database or server error. Please retry; your changes may not have been saved.'})
if __name__=='__main__':
 init(); port=int(os.getenv('PORT','8000')); print('GrowthOS: http://localhost:'+str(port),flush=True); ThreadingHTTPServer((os.getenv('HOST','127.0.0.1'),port),Handler).serve_forever()
