import hashlib, hmac, secrets, time, threading, calendar, math, ssl
from http.cookies import SimpleCookie
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import os, sqlite3, json, re, subprocess, tempfile, uuid, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
D=Path(os.environ.get('DATA_DIR','data')); D.mkdir(parents=True,exist_ok=True); (D/'receipts').mkdir(exist_ok=True)
def db():
 c=sqlite3.connect(D/'drivecost.db'); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
with db() as c:
 c.executescript('''CREATE TABLE IF NOT EXISTS vehicles(id INTEGER PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL,startkm REAL NOT NULL); CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY,vehicle INTEGER NOT NULL REFERENCES vehicles(id),date TEXT NOT NULL,category TEXT NOT NULL,km REAL,quantity REAL,price REAL,cost REAL NOT NULL,full INTEGER NOT NULL DEFAULT 0,note TEXT,receipt TEXT);''')
ORIGIN=os.environ.get('PUBLIC_ORIGIN','').rstrip('/')
USER=os.environ.get('ADMIN_USER','admin')
PASSWORD=os.environ.get('ADMIN_PASSWORD','')
if PASSWORD.startswith('REPLACE_WITH') or len(PASSWORD)<16 or not ORIGIN.startswith('https://') or urlsplit(ORIGIN).path or urlsplit(ORIGIN).query or urlsplit(ORIGIN).fragment or not urlsplit(ORIGIN).hostname:
 raise RuntimeError('PUBLIC_ORIGIN (HTTPS) und ADMIN_PASSWORD (mindestens 16 Zeichen) konfigurieren')
SALT=secrets.token_bytes(32)
PH=hashlib.scrypt(PASSWORD.encode(),salt=SALT,n=16384,r=8,p=1)
SESSIONS={}; LOCK=threading.Lock(); ATTEMPTS=[]; OCR=threading.BoundedSemaphore(1)
with db() as c:
 c.executescript("""CREATE TABLE IF NOT EXISTS recurring(id INTEGER PRIMARY KEY,vehicle INTEGER NOT NULL REFERENCES vehicles(id),category TEXT NOT NULL,amount REAL NOT NULL,start TEXT NOT NULL,end TEXT); CREATE TABLE IF NOT EXISTS booked(rule INTEGER NOT NULL,month TEXT NOT NULL,PRIMARY KEY(rule,month));""")
def today(): return datetime.datetime.now(ZoneInfo('Europe/Berlin')).date()
def generate():
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  for r in c.execute('SELECT * FROM recurring').fetchall():
   start=datetime.date.fromisoformat(r['start']); end=min(today(),datetime.date.fromisoformat(r['end'])) if r['end'] else today(); y,m=start.year,start.month
   while (y,m)<=(end.year,end.month):
    due=datetime.date(y,m,min(start.day,calendar.monthrange(y,m)[1])); month=due.strftime('%Y-%m')
    if due<=end and c.execute('INSERT OR IGNORE INTO booked VALUES(?,?)',(r['id'],month)).rowcount:
     c.execute('INSERT INTO entries(vehicle,date,category,cost,note) VALUES(?,?,?,?,?)',(r['vehicle'],due.isoformat(),r['category'],r['amount'],'Automatische Monatsbuchung #'+str(r['id'])))
    y,m=(y+1,1) if m==12 else (y,m+1)
def worker():
 while True:
  try: generate()
  except Exception: print('Monatsbuchung fehlgeschlagen',flush=True)
  time.sleep(60)
class H(BaseHTTPRequestHandler):
 timeout=30
 server_version='DriveCost'
 sys_version=''
 def log_message(self,format,*args): pass
 def send(self,data,status=200,typ='application/json',cookie=None):
  b=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"); self.send_header('Permissions-Policy','camera=(self), microphone=(), geolocation=()'); self.send_header('Strict-Transport-Security','max-age=31536000');
  if cookie: self.send_header('Set-Cookie',cookie)
  self.end_headers(); self.wfile.write(b)
 def token(self):
  try:
   c=SimpleCookie(); c.load(self.headers.get('Cookie','')); return c['__Host-drivecost'].value
  except Exception: return ''
 def authorized(self):
  with LOCK: return SESSIONS.get(self.token(),0)>time.time()
 def do_GET(self):
  if not self.authorized():
   if self.path=='/': return self.send(Path(__file__).with_name('login.html').read_bytes(),typ='text/html; charset=utf-8')
   return self.send({'error':'Anmeldung erforderlich'},401)

  if self.path=='/': return self.send(Path(__file__).with_name('index.html').read_bytes(),typ='text/html; charset=utf-8')
  if self.path=='/api/data':
   generate()
   with db() as c: return self.send({t:[dict(r) for r in c.execute('SELECT * FROM '+t)] for t in ('vehicles','entries','recurring')})
  if self.path.startswith('/receipts/') and re.fullmatch(r'[a-f0-9]{32}\.jpg',self.path.split('/')[-1]):
   p=D/'receipts'/self.path.split('/')[-1]
   if p.exists(): return self.send(p.read_bytes(),typ='image/jpeg')
  self.send({'error':'Nicht gefunden'},404)
 def do_POST(self):
  if self.headers.get('Origin')!=ORIGIN: return self.send({'error':'Ungültiger Ursprung'},403)
  if self.path=='/api/login':
   try:
    n=int(self.headers.get('Content-Length',0)); assert 0<n<=4096
    a=json.loads(self.rfile.read(n)); now=time.time()
    with LOCK:
     ATTEMPTS[:]=[t for t in ATTEMPTS if t>now-300]
     if len(ATTEMPTS)>=10: return self.send({'error':'Zu viele Anmeldeversuche. Bitte später erneut versuchen.'},429)
     ATTEMPTS.append(now)
    valid=hmac.compare_digest(hashlib.scrypt(str(a.get('password','')).encode(),salt=SALT,n=16384,r=8,p=1),PH)
    if not valid or not hmac.compare_digest(str(a.get('username','')).encode(),USER.encode()): return self.send({'error':'Anmeldung fehlgeschlagen'},401)
    token=secrets.token_urlsafe(32)
    with LOCK:
     for k in list(SESSIONS):
      if SESSIONS[k]<=now or k==self.token(): SESSIONS.pop(k,None)
     SESSIONS[token]=now+43200; ATTEMPTS.clear()
    return self.send({'ok':True},cookie='__Host-drivecost='+token+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=43200')
   except Exception: return self.send({'error':'Ungültige Anmeldung'},400)
  if not self.authorized(): return self.send({'error':'Anmeldung erforderlich'},401)
  if self.path=='/api/logout':
   with LOCK: SESSIONS.pop(self.token(),None)
   return self.send({'ok':True},cookie='__Host-drivecost=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0')
  try:
   n=int(self.headers.get('Content-Length',0)); assert 0<n<=15*1024*1024,'Datei zu groß oder leer'; raw=self.rfile.read(n)
   if self.path=='/api/ocr':
    assert raw.startswith((b'\xff\xd8\xff',b'\x89PNG\r\n\x1a\n')), 'Nur JPEG und PNG unterstützt'
    if not OCR.acquire(blocking=False): return self.send({'error':'Belegerkennung belegt'},429)
    try:
     return self.ocr(raw)
    finally: OCR.release()
   a=json.loads(raw)
   with db() as c:
    if self.path=='/api/recurring':
     start=datetime.date.fromisoformat(a['start']); end=datetime.date.fromisoformat(a['end']) if a.get('end') else None; amount=float(a['amount']); assert start>=today()-datetime.timedelta(days=3650) and (end is None or end>=start) and math.isfinite(amount) and 0<amount<=100000 and a['category'] in ('Leasing','Versicherung'), 'Ungültige Monatsbuchung'
     c.execute('INSERT INTO recurring(vehicle,category,amount,start,end) VALUES(?,?,?,?,?)',(int(a['vehicle']),a['category'],round(amount,2),start.isoformat(),end.isoformat() if end else None))
    elif self.path=='/api/stop':
     c.execute('UPDATE recurring SET end=? WHERE id=? AND (end IS NULL OR end>?)',(today().isoformat(),int(a['id']),today().isoformat()))
    elif self.path=='/api/vehicle':
     assert a['name'].strip() and a['kind'] in ['Verbrenner','Hybrid','Elektro'] and math.isfinite(float(a['startkm'])) and float(a['startkm'])>=0,'Ungültiges Fahrzeug'; c.execute('INSERT INTO vehicles(name,kind,startkm) VALUES(?,?,?)',(a['name'],a['kind'],float(a['startkm'])))
    elif self.path=='/api/entry':
     datetime.date.fromisoformat(a['date']); v=c.execute('SELECT * FROM vehicles WHERE id=?',(a['vehicle'],)).fetchone(); assert v,'Fahrzeug fehlt'; cost=float(a['cost']); assert math.isfinite(cost) and cost>=0,'Kosten müssen positiv sein'; km=float(a['km']) if a.get('km') not in ('',None) else None; assert km is None or (math.isfinite(km) and km>=v['startkm']),'Kilometerstand kleiner als Startwert'; q=float(a['quantity']) if a.get('quantity') not in ('',None) else None; price=float(a['price']) if a.get('price') not in ('',None) else None; assert (q is None or (math.isfinite(q) and q>0)) and (price is None or (math.isfinite(price) and price>=0)),'Ungültige Menge oder Preis'; receipt=a.get('receipt') or None; assert not receipt or re.fullmatch(r'[a-f0-9]{32}\.jpg',receipt),'Ungültiger Beleg'; fields=(a['vehicle'],a['date'],a['category'],km,q,price,cost,int(bool(a.get('full'))),a.get('note',''),receipt)
     if a.get('id'): c.execute('UPDATE entries SET vehicle=?,date=?,category=?,km=?,quantity=?,price=?,cost=?,full=?,note=?,receipt=? WHERE id=?',fields+(a['id'],))
     else: c.execute('INSERT INTO entries(vehicle,date,category,km,quantity,price,cost,full,note,receipt) VALUES(?,?,?,?,?,?,?,?,?,?)',fields)
    elif self.path=='/api/delete': c.execute('DELETE FROM entries WHERE id=?',(a['id'],))
    else: return self.send({'error':'Nicht gefunden'},404)
   self.send({'ok':True})
  except Exception: self.send({'error':'Ungültige Eingabe oder Verarbeitung fehlgeschlagen'},400)
 def ocr(self,raw):
    with tempfile.TemporaryDirectory() as t:
     p=Path(t)/'input'; p.write_bytes(raw); out=Path(t)/'receipt.jpg'; subprocess.run(['convert','-limit','memory','128MiB','-limit','map','128MiB','-limit','disk','128MiB','-limit','area','32MP',str(p),'-auto-orient','-resize','2200x2200>',str(out)],check=True,timeout=25); s=subprocess.check_output(['tesseract',str(out),'stdout','-l','deu+eng'],timeout=45).decode(); name=uuid.uuid4().hex+'.jpg'; (D/'receipts'/name).write_bytes(out.read_bytes())
    vals={}; patterns={'cost':r'(?:gesamt(?:betrag|summe)?|summe|total|zahlbetrag)\s*[:€ ]*([0-9]+[,.][0-9]{2})(?!\d)','quantity':r'([0-9]+[,.][0-9]{2,3})\s*(?:Liter|ltr|l\b|kWh)','price':r'([0-9]+[,.][0-9]{2,3})\s*(?:EUR|€)?\s*/\s*(?:l\b|Liter|kWh)'}
    for k,p in patterns.items():
     m=re.search(p,s,re.I)
     if m: vals[k]=float(m.group(1).replace(',','.'))
    return self.send({'text':s,'receipt':name,**vals})

if __name__=='__main__':
 threading.Thread(target=worker,daemon=True).start()
 ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8080'))),H).serve_forever()
