import os, tempfile, subprocess, time, urllib.request, urllib.error, json
with tempfile.TemporaryDirectory() as d:
 env=dict(os.environ,DATA_DIR=d,PORT='18765',PUBLIC_ORIGIN='https://test.example',ADMIN_PASSWORD='a-strong-test-password')
 p=subprocess.Popen(['python','app.py'],env=env)
 try:
  time.sleep(2)
  def req(path,body=None,cookie=None,origin='https://test.example'):
   headers={'Origin':origin};headers.update({'Cookie':cookie} if cookie else {})
   r=urllib.request.Request('http://127.0.0.1:18765'+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
   try:
    with urllib.request.urlopen(r) as x:return x.status,x.headers,x.read()
   except urllib.error.HTTPError as x:return x.code,x.headers,x.read()
  assert req('/api/data')[0]==401
  assert req('/receipts/'+'a'*32+'.jpg')[0]==401
  assert req('/api/login',{'username':'admin','password':'wrong'})[0]==401
  st,h,_=req('/api/login',{'username':'admin','password':'a-strong-test-password'});assert st==200;cookie=h['Set-Cookie'].split(';')[0];assert 'Secure' in h['Set-Cookie']
  assert req('/api/vehicle',{'name':'Cupra','kind':'Verbrenner','startkm':0},cookie,'https://evil.example')[0]==403
  assert req('/api/vehicle',{'name':'Cupra','kind':'Verbrenner','startkm':0},cookie)[0]==200
  assert req('/api/recurring',{'vehicle':1,'category':'Leasing','amount':500,'start':'2026-10-01','end':''},cookie)[0]==200
  a=json.loads(req('/api/data',cookie=cookie)[2]);b=json.loads(req('/api/data',cookie=cookie)[2]);assert a==b and len(a['entries'])>=1
  assert req('/api/stop',{'id':1},cookie)[0]==200
  assert req('/api/logout',{},cookie)[0]==200 and req('/api/data',cookie=cookie)[0]==401
  print('PASS: auth, receipts, wrong password, cookie, CSRF, vehicle, recurring idempotency, stop, logout')
 finally:p.terminate();p.wait()
