#!/usr/bin/env python3
# CrucibleCpp admin/telemetry service.
# Console v3
# Python 3.5 compatible; standard library only.
import base64
import binascii
import hashlib
import hmac
import html
import http.cookies
import http.server
import json
import os
import sqlite3
import socketserver
import sys
import threading
import time
import urllib.parse

CONFIG_PATH = '/etc/cruciblecpp-admin/config.json'
DB_PATH = '/var/lib/cruciblecpp-admin/telemetry.db'
PROJECT = 'CrucibleCpp'
ONLINE_SECONDS = 300
SESSION_SECONDS = 8 * 3600
MAX_BODY = 16384
COOKIE_NAME = 'cc_admin'

CONFIG = {}
DB_LOCK = threading.Lock()
SESSIONS = {}
LOGIN_FAILURES = {}
FAILURE_LOCK = threading.Lock()


def load_config():
    with open(CONFIG_PATH, 'r') as handle:
        return json.load(handle)


def db_connect():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    directory = os.path.dirname(DB_PATH)
    if not os.path.isdir(directory):
        os.makedirs(directory, 0o750)
    connection = db_connect()
    connection.execute('PRAGMA journal_mode=WAL')
    connection.execute('''CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        first_seen INTEGER NOT NULL,
        last_seen INTEGER NOT NULL,
        launches INTEGER NOT NULL DEFAULT 0,
        preprocesses INTEGER NOT NULL DEFAULT 0,
        last_version TEXT,
        platform TEXT
    )''')
    connection.execute('''CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        event TEXT NOT NULL,
        ts INTEGER NOT NULL
    )''')
    connection.execute('''CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        message TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        version TEXT,
        platform TEXT,
        status TEXT NOT NULL DEFAULT 'new'
    )''')
    try:
        connection.execute("ALTER TABLE feedback ADD COLUMN status TEXT NOT NULL DEFAULT 'new'")
    except sqlite3.OperationalError:
        pass
    connection.execute('CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback(created_at)')
    connection.execute('CREATE INDEX IF NOT EXISTS idx_feedback_status ON feedback(status)')
    connection.execute('CREATE INDEX IF NOT EXISTS idx_users_seen ON users(last_seen)')
    connection.execute('CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)')
    connection.commit()
    connection.close()


def now():
    return int(time.time())


def client_ip(handler):
    forwarded = handler.headers.get('X-Forwarded-For', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return handler.client_address[0] if handler.client_address else 'unknown'


def too_many_failures(ip):
    cutoff = time.time() - 60
    with FAILURE_LOCK:
        failures = [item for item in LOGIN_FAILURES.get(ip, []) if item >= cutoff]
        LOGIN_FAILURES[ip] = failures
        return len(failures) >= 6


def record_failure(ip):
    with FAILURE_LOCK:
        LOGIN_FAILURES.setdefault(ip, []).append(time.time())


def verify_password(password):
    salt = binascii.unhexlify(CONFIG['salt'])
    iterations = int(CONFIG['iterations'])
    expected = CONFIG['hash'].lower()
    actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt,
                                  iterations, dklen=32).hex()
    return hmac.compare_digest(actual, expected)


def parse_cookie(handler):
    raw = handler.headers.get('Cookie', '')
    cookie = http.cookies.SimpleCookie()
    try:
        cookie.load(raw)
    except Exception:
        return None
    if COOKIE_NAME not in cookie:
        return None
    return cookie[COOKIE_NAME].value


def current_session(handler):
    token = parse_cookie(handler)
    if not token:
        return None
    with DB_LOCK:
        session = SESSIONS.get(token)
        if not session:
            return None
        if session['expires'] < time.time():
            SESSIONS.pop(token, None)
            return None
        return session


def create_session():
    token = binascii.hexlify(os.urandom(32)).decode('ascii')
    with DB_LOCK:
        SESSIONS[token] = {'expires': time.time() + SESSION_SECONDS}
    return token


def drop_session(handler):
    token = parse_cookie(handler)
    if token:
        with DB_LOCK:
            SESSIONS.pop(token, None)


def send(handler, status, body, content_type='text/html; charset=utf-8', headers=None):
    data = body.encode('utf-8') if isinstance(body, str) else body
    handler.send_response(status)
    handler.send_header('Content-Type', content_type)
    handler.send_header('Content-Length', str(len(data)))
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.send_header('X-Frame-Options', 'DENY')
    handler.send_header('Referrer-Policy', 'no-referrer')
    handler.send_header('Cache-Control', 'no-store')
    if headers:
        for name, value in headers:
            handler.send_header(name, value)
    handler.end_headers()
    try:
        handler.wfile.write(data)
    except (BrokenPipeError, ConnectionResetError):
        pass


def json_response(handler, status, payload):
    return send(handler, status,
                json.dumps(payload, ensure_ascii=False),
                'application/json; charset=utf-8')


def redirect(handler, location, headers=None):
    handler.send_response(302)
    handler.send_header('Location', location)
    handler.send_header('Content-Length', '0')
    if headers:
        for name, value in headers:
            handler.send_header(name, value)
    handler.end_headers()


LOGIN_PAGE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CrucibleCpp Console · Sign in</title>
<style>
:root { --bg:#061311; --panel:#0b2621; --line:rgba(89,184,167,.2); --text:#edf9f5; --muted:#8fb5ac; --accent:#35e0bf; --accent2:#b8f25e; --danger:#ff8b84; }
* { box-sizing:border-box; }
body {
  margin:0; min-height:100vh; display:grid; place-items:center; color:var(--text);
  background:radial-gradient(1000px 700px at 80% -10%,rgba(30,130,112,.32),transparent 65%),
             radial-gradient(700px 500px at 0% 105%,rgba(184,242,94,.07),transparent 60%),var(--bg);
  font:14px/1.5 "Segoe UI",system-ui,-apple-system,sans-serif;
}
.shell {
  width:min(960px,calc(100% - 32px)); display:grid; grid-template-columns:1.1fr .9fr;
  border:1px solid var(--line); border-radius:22px; overflow:hidden;
  box-shadow:0 30px 100px rgba(0,0,0,.48); background:rgba(7,24,21,.74);
}
.brandside { padding:46px 44px; background:linear-gradient(150deg,rgba(18,66,57,.9),rgba(5,19,16,.96)); position:relative; overflow:hidden; }
.brandside:after { content:""; position:absolute; width:340px; height:340px; right:-120px; bottom:-160px; border-radius:50%; background:radial-gradient(circle,rgba(53,224,191,.2),transparent 68%); }
.logo { width:48px; height:48px; border-radius:13px; display:grid; place-items:center; background:linear-gradient(135deg,var(--accent),var(--accent2)); color:#03130f; font-weight:900; font-size:21px; }
.brandside h1 { margin:22px 0 8px; font-size:30px; letter-spacing:-.7px; }
.brandside p { margin:0; color:var(--muted); max-width:360px; }
.features { list-style:none; padding:0; margin:32px 0 0; display:grid; gap:13px; position:relative; z-index:1; }
.features li { display:flex; gap:10px; align-items:flex-start; color:#cfe9e2; font-size:13px; }
.features i { width:7px; height:7px; border-radius:50%; background:var(--accent); margin-top:7px; box-shadow:0 0 10px rgba(53,224,191,.7); }
.logincard { padding:48px 42px; display:flex; flex-direction:column; justify-content:center; background:rgba(8,28,24,.85); }
.logincard .eyebrow { color:var(--accent); font-size:10px; letter-spacing:2px; text-transform:uppercase; }
.logincard h2 { margin:8px 0 5px; font-size:23px; }
.logincard .sub { color:var(--muted); font-size:12px; margin-bottom:27px; }
label { display:block; color:var(--muted); font-size:12px; margin-bottom:7px; }
input { width:100%; padding:13px 14px; border-radius:10px; border:1px solid var(--line); background:#041612; color:var(--text); outline:none; font-size:16px; }
input:focus { border-color:rgba(53,224,191,.7); box-shadow:0 0 0 3px rgba(53,224,191,.1); }
button { margin-top:17px; width:100%; padding:13px; border:0; border-radius:10px; background:linear-gradient(135deg,var(--accent),#9cf2d6); color:#041713; font-weight:800; font-size:14px; cursor:pointer; }
button:hover { filter:brightness(1.06); }
.err { color:var(--danger); font-size:12px; margin-top:12px; }
.foot { color:var(--muted); font-size:10px; margin-top:25px; }
@media(max-width:760px) { .shell { grid-template-columns:1fr; } .brandside { padding:30px 26px; } .brandside h1 { font-size:24px; } .features { display:none; } .logincard { padding:32px 26px; } }
</style>
</head>
<body>
<div class="shell">
  <section class="brandside">
    <div class="logo">C</div>
    <h1>CrucibleCpp<br>Control Center</h1>
    <p>实时观察安装、启动、预处理和用户反馈。</p>
    <ul class="features">
      <li><i></i><span>最近 5 分钟在线用户与 7 日活跃趋势</span></li>
      <li><i></i><span>GUI / CLI 启动与成功预处理统计</span></li>
      <li><i></i><span>匿名用户明细、搜索与分页</span></li>
      <li><i></i><span>意见反馈收件箱与状态管理</span></li>
    </ul>
  </section>
  <section class="logincard">
    <span class="eyebrow">Admin access</span>
    <h2>登录控制台</h2>
    <div class="sub">需要管理员密码 · 仅限授权访问</div>
    <form method="post" action="/admin/login">
      <label for="password">访问密码</label>
      <input id="password" name="password" type="password" autocomplete="current-password" autofocus>
      <button type="submit">进入控制台</button>
    </form>
    {{ERROR}}
    <div class="foot">CrucibleCpp · STABLE · secure session</div>
  </section>
</div>
</body>
</html>
'''


DASHBOARD_PAGE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CrucibleCpp Console</title>
<style>
:root {
  --bg:#061311; --bg2:#081b18; --panel:#0c2622; --panel2:#102f2a;
  --line:rgba(89,184,167,.18); --text:#edf9f5; --muted:#8fb5ac;
  --accent:#35e0bf; --accent2:#b8f25e; --gold:#f2c75c; --danger:#ff7a72;
  --shadow:0 18px 50px rgba(0,0,0,.28);
}
* { box-sizing:border-box; }
html,body { height:100%; }
body {
  margin:0; color:var(--text); background:
    radial-gradient(1100px 600px at 75% -15%,rgba(28,118,102,.3),transparent 65%),
    radial-gradient(700px 500px at 0% 100%,rgba(184,242,94,.06),transparent 60%),
    var(--bg);
  font:14px/1.55 "Segoe UI",system-ui,-apple-system,sans-serif;
  -webkit-font-smoothing:antialiased;
}
button,input,select { font:inherit; }
a { color:inherit; }
.shell { display:flex; min-height:100vh; }
.sidebar {
  width:236px; flex:0 0 236px; padding:22px 14px 16px; border-right:1px solid var(--line);
  background:linear-gradient(180deg,rgba(10,35,31,.94),rgba(4,16,14,.96));
  display:flex; flex-direction:column; position:sticky; top:0; height:100vh;
}
.brand { display:flex; align-items:center; gap:11px; padding:2px 8px 22px; }
.logo {
  width:38px; height:38px; border-radius:11px; display:grid; place-items:center;
  background:linear-gradient(135deg,var(--accent),var(--accent2)); color:#03130f;
  font-weight:900; font-size:17px; letter-spacing:-1px;
  box-shadow:0 0 24px rgba(53,224,191,.24);
}
.brand b { display:block; font-size:14px; letter-spacing:.4px; }
.brand small { display:block; color:var(--muted); font-size:10px; letter-spacing:1.2px; text-transform:uppercase; }
.nav-label { color:var(--muted); font-size:10px; letter-spacing:1.5px; text-transform:uppercase; padding:10px 12px 7px; }
.nav { display:flex; flex-direction:column; gap:4px; }
.nav button {
  border:0; background:transparent; color:var(--muted); text-align:left; cursor:pointer;
  padding:10px 12px; border-radius:9px; display:flex; align-items:center; gap:10px;
}
.nav button:hover { color:var(--text); background:rgba(53,224,191,.06); }
.nav button.active { color:#061311; background:linear-gradient(135deg,var(--accent),#8deecf); font-weight:700; }
.nav button .ico { width:17px; text-align:center; opacity:.85; }
.side-foot { margin-top:auto; padding:14px 10px 2px; border-top:1px solid var(--line); color:var(--muted); font-size:11px; }
.side-foot b { color:var(--accent); }
.main { flex:1; min-width:0; }
.topbar {
  min-height:86px; padding:18px 30px; display:flex; align-items:center; gap:16px;
  border-bottom:1px solid var(--line); background:rgba(6,19,17,.56); backdrop-filter:blur(12px);
  position:sticky; top:0; z-index:5;
}
.menu-btn { display:none; border:1px solid var(--line); background:var(--panel); color:var(--text); border-radius:8px; width:36px; height:34px; cursor:pointer; }
.topbar h1 { margin:0; font-size:20px; letter-spacing:.2px; }
.topbar p { margin:2px 0 0; color:var(--muted); font-size:12px; }
.top-actions { margin-left:auto; display:flex; align-items:center; gap:14px; color:var(--muted); font-size:12px; }
.live { display:inline-flex; align-items:center; gap:7px; color:var(--accent); }
.live i { width:7px; height:7px; border-radius:50%; background:var(--accent); box-shadow:0 0 0 4px rgba(53,224,191,.1); animation:pulse 2.1s infinite; }
@keyframes pulse { 50% { box-shadow:0 0 0 8px rgba(53,224,191,0); } }
.logout { border:1px solid var(--line); padding:7px 11px; border-radius:8px; text-decoration:none; }
.logout:hover { color:var(--text); border-color:var(--accent); }
.content { padding:24px 30px 55px; max-width:1500px; margin:0 auto; }
.view[hidden] { display:none; }
.kpis { display:grid; grid-template-columns:repeat(5,1fr); gap:13px; margin-bottom:18px; }
.kpi {
  background:linear-gradient(145deg,rgba(16,49,43,.9),rgba(8,27,24,.92));
  border:1px solid var(--line); border-radius:14px; padding:16px 17px; box-shadow:var(--shadow);
  position:relative; overflow:hidden;
}
.kpi:after { content:""; position:absolute; right:-30px; top:-35px; width:100px; height:100px; border-radius:50%; background:rgba(53,224,191,.05); }
.kpi .k { color:var(--muted); font-size:10px; letter-spacing:1.2px; text-transform:uppercase; }
.kpi .v { font-size:30px; line-height:1.1; font-weight:800; margin-top:7px; letter-spacing:-.7px; }
.kpi .s { color:var(--muted); font-size:11px; margin-top:5px; }
.kpi.online .v { color:var(--accent); }
.kpi.feedback .v { color:var(--gold); }
.grid2 { display:grid; grid-template-columns:minmax(0,1.55fr) minmax(320px,.8fr); gap:16px; margin-bottom:17px; }
.panel { background:linear-gradient(145deg,rgba(13,40,36,.92),rgba(7,24,21,.92)); border:1px solid var(--line); border-radius:15px; box-shadow:var(--shadow); overflow:hidden; }
.panel-head { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:15px 17px; border-bottom:1px solid var(--line); }
.panel-head h2 { margin:0; font-size:13px; letter-spacing:.3px; }
.panel-head span { color:var(--muted); font-size:11px; }
.chart-wrap { padding:13px 14px 8px; }
.chart-wrap svg { display:block; width:100%; height:245px; overflow:visible; }
.chart-legend { display:flex; gap:18px; padding:0 17px 14px; color:var(--muted); font-size:11px; }
.chart-legend i { display:inline-block; width:8px; height:8px; border-radius:3px; margin-right:6px; }
.online-list { padding:4px 0 8px; }
.online-row { display:flex; align-items:center; gap:9px; padding:9px 17px; border-bottom:1px solid rgba(89,184,167,.08); }
.online-row:last-child { border-bottom:0; }
.dot { width:7px; height:7px; border-radius:50%; background:var(--accent); box-shadow:0 0 10px rgba(53,224,191,.5); }
.online-row .id { font-family:Consolas,monospace; font-size:11px; color:var(--accent); overflow:hidden; text-overflow:ellipsis; }
.online-row .meta { margin-left:auto; color:var(--muted); font-size:10px; white-space:nowrap; }
.toolbar { display:flex; align-items:center; gap:10px; flex-wrap:wrap; padding:14px 16px; border-bottom:1px solid var(--line); }
.toolbar input, .toolbar select {
  background:#071b18; border:1px solid var(--line); color:var(--text); border-radius:8px;
  padding:8px 10px; outline:none;
}
.toolbar input { min-width:230px; flex:1; max-width:390px; }
.toolbar input:focus, .toolbar select:focus { border-color:rgba(53,224,191,.65); }
.btn { border:1px solid var(--line); background:rgba(53,224,191,.06); color:var(--text); padding:7px 11px; border-radius:8px; cursor:pointer; }
.btn:hover { border-color:var(--accent); color:var(--accent); }
.btn.primary { background:linear-gradient(135deg,var(--accent),#8deecf); color:#041713; border:0; font-weight:700; }
.btn.danger { color:#ffaaa4; }
.btn:disabled { opacity:.45; cursor:default; }
table { width:100%; border-collapse:collapse; }
th,td { text-align:left; padding:11px 16px; border-bottom:1px solid rgba(89,184,167,.09); font-size:12px; }
th { color:var(--muted); font-size:10px; letter-spacing:.8px; text-transform:uppercase; font-weight:600; background:rgba(4,18,15,.35); }
tr:hover td { background:rgba(53,224,191,.025); }
td.mono { font-family:Consolas,monospace; color:var(--accent); font-size:11px; }
td.muted { color:var(--muted); white-space:nowrap; }
.num { font-variant-numeric:tabular-nums; font-weight:700; }
.pill { display:inline-flex; align-items:center; gap:5px; padding:3px 8px; border-radius:20px; font-size:10px; border:1px solid var(--line); color:var(--muted); }
.pill.on { color:var(--accent); border-color:rgba(53,224,191,.35); background:rgba(53,224,191,.06); }
.pill.gold { color:var(--gold); border-color:rgba(242,199,92,.3); background:rgba(242,199,92,.06); }
.empty { padding:40px 18px; color:var(--muted); text-align:center; font-size:12px; }
.pager { display:flex; align-items:center; justify-content:space-between; padding:12px 16px; color:var(--muted); font-size:11px; }
.pager .btns { display:flex; gap:7px; }
.feedback-list { display:flex; flex-direction:column; }
.fb { padding:16px 17px; border-bottom:1px solid rgba(89,184,167,.1); }
.fb:last-child { border-bottom:0; }
.fb-top { display:flex; align-items:center; gap:9px; flex-wrap:wrap; }
.fb-msg { margin:9px 0 10px; white-space:pre-wrap; word-break:break-word; color:#dceee8; font-size:13px; }
.fb-meta { color:var(--muted); font-size:10px; display:flex; gap:12px; flex-wrap:wrap; }
.fb-actions { display:flex; gap:7px; margin-left:auto; }
.fb-actions button { padding:4px 8px; font-size:10px; }
.filters { display:flex; gap:7px; padding:13px 16px; border-bottom:1px solid var(--line); flex-wrap:wrap; }
.filters button { border:1px solid var(--line); background:transparent; color:var(--muted); border-radius:20px; padding:6px 12px; cursor:pointer; font-size:11px; }
.filters button.active { color:#041713; background:var(--accent); border-color:var(--accent); font-weight:700; }
.toast {
  position:fixed; right:24px; bottom:24px; padding:11px 16px; border-radius:9px;
  background:#0d2e28; border:1px solid var(--line); color:var(--text); box-shadow:var(--shadow);
  transform:translateY(20px); opacity:0; pointer-events:none; transition:.25s; z-index:20;
}
.toast.show { transform:none; opacity:1; }
.loading { opacity:.55; }
@media (max-width:1100px) { .kpis { grid-template-columns:repeat(3,1fr); } .grid2 { grid-template-columns:1fr; } }
@media (max-width:760px) {
  .sidebar { position:fixed; left:0; top:0; z-index:15; transform:translateX(-100%); transition:.25s; box-shadow:20px 0 60px rgba(0,0,0,.5); }
  .sidebar.open { transform:none; }
  .menu-btn { display:block; }
  .topbar { padding:14px 16px; }
  .topbar h1 { font-size:17px; }
  .top-actions .live, .top-actions #clock { display:none; }
  .content { padding:16px 12px 45px; }
  .kpis { grid-template-columns:repeat(2,1fr); gap:9px; }
  .kpi { padding:13px; }
  .kpi .v { font-size:24px; }
  .grid2 { gap:11px; }
  th,td { padding:9px 10px; }
}
</style>
</head>
<body>
<div class="shell">
  <aside class="sidebar" id="sidebar">
    <div class="brand"><div class="logo">C</div><div><b>CrucibleCpp</b><small>Control Center</small></div></div>
    <div class="nav-label">Workspace</div>
    <div class="nav">
      <button data-view="overview" class="active"><span class="ico">◈</span>概览</button>
      <button data-view="users"><span class="ico">◎</span>用户</button>
      <button data-view="feedback"><span class="ico">✦</span>意见反馈<span id="fbBadge" class="pill gold" style="margin-left:auto;display:none"></span></button>
    </div>
    <div class="side-foot"><span class="live"><i></i>系统在线</span><br><b>STABLE</b> · v3.1.3 · <span id="sideTime"></span></div>
  </aside>
  <div class="main">
    <header class="topbar">
      <button class="menu-btn" id="menuBtn">☰</button>
      <div><h1 id="pageTitle">概览</h1><p id="pageSub">Campaign telemetry &amp; feedback overview</p></div>
      <div class="top-actions">
        <span class="live"><i></i>实时</span>
        <span id="clock"></span>
        <a class="logout" href="/admin/logout">退出</a>
      </div>
    </header>
    <div class="content">
      <section class="view" id="view-overview">
        <div class="kpis">
          <div class="kpi online"><div class="k">实时在线 / 5m</div><div class="v" id="kOnline">—</div><div class="s" id="kActive">—</div></div>
          <div class="kpi"><div class="k">累计用户</div><div class="v" id="kUsers">—</div><div class="s" id="kGui">—</div></div>
          <div class="kpi"><div class="k">总启动</div><div class="v" id="kLaunches">—</div><div class="s" id="kEvents24">—</div></div>
          <div class="kpi"><div class="k">总预处理</div><div class="v" id="kPreproc">—</div><div class="s" id="kEvents7">—</div></div>
          <div class="kpi feedback"><div class="k">待处理反馈</div><div class="v" id="kFeedback">—</div><div class="s" id="kFeedbackTotal">—</div></div>
        </div>
        <div class="grid2">
          <div class="panel">
            <div class="panel-head"><h2>活动趋势</h2><span>最近 14 天事件</span></div>
            <div class="chart-wrap"><svg id="activityChart" viewBox="0 0 760 260" preserveAspectRatio="none"></svg></div>
            <div class="chart-legend"><span><i style="background:#35e0bf"></i>预处理</span><span><i style="background:#b8f25e"></i>启动</span></div>
          </div>
          <div class="panel">
            <div class="panel-head"><h2>最近活跃用户</h2><span>按最后活跃排序</span></div>
            <div class="online-list" id="recentUsers"></div>
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h2>最新反馈</h2><span id="recentFeedbackCount">—</span></div>
          <div class="feedback-list" id="recentFeedback"></div>
        </div>
      </section>
      <section class="view" id="view-users" hidden>
        <div class="panel">
          <div class="toolbar">
            <input id="userSearch" placeholder="搜索匿名 ID / 版本 / 平台">
            <select id="userSort">
              <option value="last_seen">最后活跃</option>
              <option value="launches">启动次数</option>
              <option value="preprocesses">预处理次数</option>
              <option value="first_seen">首次出现</option>
            </select>
            <button class="btn" id="userRefresh">刷新</button>
            <span id="userTotal" style="color:var(--muted);font-size:11px;margin-left:auto"></span>
          </div>
          <div id="usersTable"></div>
          <div class="pager"><span id="userPageInfo">—</span><div class="btns"><button class="btn" id="userPrev">上一页</button><button class="btn" id="userNext">下一页</button></div></div>
        </div>
      </section>
      <section class="view" id="view-feedback" hidden>
        <div class="panel">
          <div class="filters" id="feedbackFilters">
            <button data-status="" class="active">全部</button>
            <button data-status="new">待处理</button>
            <button data-status="read">已读</button>
            <button data-status="archived">已归档</button>
            <button class="btn" id="feedbackRefresh" style="margin-left:auto">刷新</button>
          </div>
          <div class="feedback-list" id="feedbackList"></div>
        </div>
      </section>
    </div>
  </div>
</div>
<div class="toast" id="toast"></div>
<script>
const $ = (s) => document.querySelector(s);
const state = { view: 'overview', userPage: 1, userSearch: '', userSort: 'last_seen', feedbackStatus: '' };
const esc = (v) => String(v == null ? '' : v).replace(/[&<>"]/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt = (ts) => {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  return d.toLocaleString('zh-CN', {month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit'});
};
function toast(text) {
  const el = $('#toast'); el.textContent = text; el.classList.add('show');
  clearTimeout(toast.timer); toast.timer = setTimeout(() => el.classList.remove('show'), 2200);
}
async function api(path, options) {
  const res = await fetch(path, Object.assign({credentials:'same-origin'}, options || {}));
  if (res.status === 401) { location.reload(); throw new Error('unauthorized'); }
  if (!res.ok) throw new Error('HTTP ' + res.status);
  return await res.json();
}
function setView(view) {
  state.view = view;
  document.querySelectorAll('.nav button').forEach((b) => b.classList.toggle('active', b.dataset.view === view));
  document.querySelectorAll('.view').forEach((v) => { v.hidden = v.id !== 'view-' + view; });
  const titles = {overview:['概览','Campaign telemetry & feedback overview'], users:['用户','Anonymous installations & usage'], feedback:['意见反馈','Read and triage user feedback']};
  $('#pageTitle').textContent = titles[view][0];
  $('#pageSub').textContent = titles[view][1];
  if (view === 'overview') loadOverview();
  if (view === 'users') loadUsers();
  if (view === 'feedback') loadFeedback();
  $('#sidebar').classList.remove('open');
}
document.querySelectorAll('.nav button').forEach((b) => b.addEventListener('click', () => setView(b.dataset.view)));
$('#menuBtn').addEventListener('click', () => $('#sidebar').classList.toggle('open'));

function drawChart(a) {
  const svg = $('#activityChart');
  const W = 760, H = 260, L = 28, R = 8, T = 12, B = 28;
  const max = Math.max(1, ...a.total);
  const x = (i) => L + (W - L - R) * (a.total.length <= 1 ? 0 : i / (a.total.length - 1));
  const y = (v) => T + (H - T - B) * (1 - v / max);
  const line = (values) => values.map((v, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1)).join(' ');
  let grid = '';
  for (let i = 0; i <= 4; i++) {
    const gy = T + (H - T - B) * i / 4;
    grid += '<line x1="' + L + '" y1="' + gy + '" x2="' + (W - R) + '" y2="' + gy + '" stroke="rgba(143,181,172,.13)" stroke-dasharray="3 5"/>';
  }
  const area = line(a.total) + ' L' + x(a.total.length - 1) + ' ' + (H - B) + ' L' + x(0) + ' ' + (H - B) + ' Z';
  const labels = a.days.map((d, i) => i % Math.ceil(a.days.length / 7) === 0 || i === a.days.length - 1
    ? '<text x="' + x(i) + '" y="' + (H - 7) + '" fill="rgba(143,181,172,.8)" font-size="10" text-anchor="middle">' + esc(d) + '</text>' : '').join('');
  const dots = a.total.map((v, i) => '<circle cx="' + x(i) + '" cy="' + y(v) + '" r="2.5" fill="#35e0bf"><title>' + esc(a.days[i]) + ': ' + v + '</title></circle>').join('');
  svg.innerHTML = '<defs><linearGradient id="areaFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#35e0bf" stop-opacity=".22"/><stop offset="1" stop-color="#35e0bf" stop-opacity="0"/></linearGradient></defs>' +
    grid + '<path d="' + area + '" fill="url(#areaFill)"/>' +
    '<path d="' + line(a.launch) + '" fill="none" stroke="#b8f25e" stroke-width="1.6" stroke-dasharray="4 5" opacity=".85"/>' +
    '<path d="' + line(a.preprocess) + '" fill="none" stroke="#35e0bf" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>' +
    dots + labels;
}
async function loadOverview() {
  try {
    const d = await api('/admin/api/overview');
    $('#kOnline').textContent = d.online;
    $('#kActive').textContent = '24h ' + d.active_24h + ' · 7d ' + d.active_7d;
    $('#kUsers').textContent = d.users;
    $('#kGui').textContent = 'GUI ' + d.gui_users + ' · CLI ' + d.cli_users;
    $('#kLaunches').textContent = d.launches;
    $('#kEvents24').textContent = '24h 事件 ' + d.events_24h;
    $('#kPreproc').textContent = d.preprocesses;
    $('#kEvents7').textContent = '7d 事件 ' + d.events_7d;
    $('#kFeedback').textContent = d.feedback_new;
    $('#kFeedbackTotal').textContent = '累计 ' + d.feedback_total + ' 条';
    const badge = $('#fbBadge');
    badge.textContent = d.feedback_new || '';
    badge.style.display = d.feedback_new ? 'inline-flex' : 'none';
    const users = $('#recentUsers');
    users.innerHTML = d.recent_users.length ? d.recent_users.map((u) =>
      '<div class="online-row"><span class="dot"></span><span class="id">' + esc(u.id.slice(0, 12)) + '</span><span class="meta">' + fmt(u.last_seen) + '</span></div>'
    ).join('') : '<div class="empty">暂无用户数据</div>';
    const fb = $('#recentFeedback');
    fb.innerHTML = d.recent_feedback.length ? d.recent_feedback.map((f) =>
      '<div class="fb"><div class="fb-top"><span class="pill ' + (f.status === 'new' ? 'gold' : '') + '">' + esc(f.status) + '</span><span class="fb-meta">' + esc(f.user_id.slice(0, 12)) + ' · ' + fmt(f.created_at) + '</span></div><div class="fb-msg">' + esc(f.message) + '</div></div>'
    ).join('') : '<div class="empty">还没有用户提交反馈</div>';
    $('#recentFeedbackCount').textContent = d.feedback_new + ' 条待处理';
    const a = await api('/admin/api/activity?days=14');
    drawChart(a);
  } catch (e) { toast('加载概览失败'); }
}
async function loadUsers() {
  try {
    const q = new URLSearchParams({search: state.userSearch, sort: state.userSort, page: state.userPage, limit: 25});
    const d = await api('/admin/api/users?' + q.toString());
    state.userPage = d.page;
    $('#userTotal').textContent = '共 ' + d.total + ' 位用户';
    $('#usersTable').innerHTML = d.rows.length ? '<table><thead><tr><th>匿名 ID</th><th>最后活跃</th><th>启动</th><th>预处理</th><th>版本</th><th>平台</th><th>状态</th></tr></thead><tbody>' +
      d.rows.map((u) => '<tr><td class="mono" title="' + esc(u.id) + '">' + esc(u.id.slice(0, 12)) + '</td><td class="muted">' + fmt(u.last_seen) + '</td><td class="num">' + u.launches + '</td><td class="num">' + u.preprocesses + '</td><td>' + esc(u.last_version || '—') + '</td><td class="muted">' + esc(u.platform || '—') + '</td><td><span class="pill ' + (u.last_seen >= d.online_cutoff ? 'on' : '') + '">' + (u.last_seen >= d.online_cutoff ? '在线' : '离线') + '</span></td></tr>').join('') + '</tbody></table>' :
      '<div class="empty">没有匹配用户</div>';
    const pages = Math.max(1, Math.ceil(d.total / d.limit));
    $('#userPageInfo').textContent = '第 ' + d.page + ' / ' + pages + ' 页';
    $('#userPrev').disabled = d.page <= 1;
    $('#userNext').disabled = d.page >= pages;
  } catch (e) { toast('加载用户失败'); }
}
async function loadFeedback() {
  try {
    const q = state.feedbackStatus ? '?status=' + encodeURIComponent(state.feedbackStatus) : '';
    const d = await api('/admin/api/feedback' + q);
    const list = $('#feedbackList');
    list.innerHTML = d.rows.length ? d.rows.map((f) => {
      const statusText = f.status === 'new' ? '待处理' : f.status === 'read' ? '已读' : '已归档';
      return '<div class="fb"><div class="fb-top"><span class="pill ' + (f.status === 'new' ? 'gold' : f.status === 'read' ? 'on' : '') + '">' + statusText + '</span><span class="fb-meta">' + esc(f.user_id.slice(0, 12)) + ' · ' + fmt(f.created_at) + ' · ' + esc(f.version || '—') + ' / ' + esc(f.platform || '—') + '</span><div class="fb-actions">' +
        (f.status !== 'read' ? '<button class="btn" data-action="read" data-id="' + f.id + '">标为已读</button>' : '') +
        (f.status !== 'archived' ? '<button class="btn" data-action="archived" data-id="' + f.id + '">归档</button>' : '') +
        '<button class="btn danger" data-action="delete" data-id="' + f.id + '">删除</button></div></div><div class="fb-msg">' + esc(f.message) + '</div></div>';
    }).join('') : '<div class="empty">没有反馈</div>';
    list.querySelectorAll('[data-action]').forEach((b) => b.addEventListener('click', () => feedbackAction(b.dataset.action, Number(b.dataset.id))));
    document.querySelectorAll('#feedbackFilters [data-status]').forEach((b) => b.classList.toggle('active', b.dataset.status === state.feedbackStatus));
  } catch (e) { toast('加载反馈失败'); }
}
async function feedbackAction(action, id) {
  if (action === 'delete' && !confirm('确定删除这条反馈？')) return;
  try {
    await api('/admin/api/feedback/' + (action === 'delete' ? 'delete' : 'status'), {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(action === 'delete' ? {id:id} : {id:id, status:action})
    });
    toast(action === 'delete' ? '已删除' : '状态已更新');
    loadFeedback();
    if (state.view === 'overview') loadOverview();
  } catch (e) { toast('操作失败'); }
}
document.querySelectorAll('#feedbackFilters [data-status]').forEach((b) => b.addEventListener('click', () => { state.feedbackStatus = b.dataset.status; loadFeedback(); }));
$('#userSearch').addEventListener('input', (e) => { clearTimeout(window._searchTimer); window._searchTimer = setTimeout(() => { state.userSearch = e.target.value.trim(); state.userPage = 1; loadUsers(); }, 260); });
$('#userSort').addEventListener('change', (e) => { state.userSort = e.target.value; state.userPage = 1; loadUsers(); });
$('#userRefresh').addEventListener('click', loadUsers);
$('#feedbackRefresh').addEventListener('click', loadFeedback);
$('#userPrev').addEventListener('click', () => { if (state.userPage > 1) { state.userPage--; loadUsers(); } });
$('#userNext').addEventListener('click', () => { state.userPage++; loadUsers(); });
function clock() {
  const d = new Date();
  $('#clock').textContent = d.toLocaleTimeString('zh-CN', {hour:'2-digit', minute:'2-digit'});
  $('#sideTime').textContent = d.toLocaleDateString('zh-CN', {month:'2-digit', day:'2-digit'});
}
clock(); setInterval(clock, 30000);
loadOverview();
setInterval(() => { if (state.view === 'overview' && !document.hidden) loadOverview(); }, 15000);
</script>
</body>
</html>
'''


def render_login(error=''):
    message = '<div class="err">%s</div>' % html.escape(error) if error else ''
    return LOGIN_PAGE.replace('{{ERROR}}', message)


def render_dashboard():
    return DASHBOARD_PAGE

class Handler(http.server.BaseHTTPRequestHandler):
    server_version = 'CrucibleCppAdmin/1.0'
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        sys.stderr.write('%s - - [%s] %s\n' % (self.client_address[0], self.log_date_time_string(), fmt % args))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == '/admin':
            return redirect(self, '/admin/')
        if path.startswith('/admin/api/'):
            return self.handle_admin_api(parsed)
        if path == '/admin/':
            if current_session(self):
                return send(self, 200, render_dashboard())
            return send(self, 200, render_login())
        if path == '/admin/logout':
            drop_session(self)
            return redirect(self, '/admin/', [('Set-Cookie', COOKIE_NAME + '=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Strict')])
        if path == '/healthz':
            return send(self, 200, 'ok', 'text/plain; charset=utf-8')
        return send(self, 404, 'not found', 'text/plain; charset=utf-8')

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith('/admin/api/'):
            return self.handle_admin_api_post(parsed)
        if parsed.path == '/admin/login':
            return self.handle_login()
        if parsed.path == '/api/telemetry':
            return self.handle_telemetry()
        if parsed.path == '/api/feedback':
            return self.handle_feedback()
        return send(self, 404, 'not found', 'text/plain; charset=utf-8')

    def handle_admin_api(self, parsed):
        if not current_session(self):
            return json_response(self, 401, {'ok': False, 'error': 'unauthorized'})
        query = urllib.parse.parse_qs(parsed.query)
        path = parsed.path
        if path == '/admin/api/overview':
            return self.api_overview()
        if path == '/admin/api/activity':
            try:
                days = max(7, min(30, int((query.get('days') or ['14'])[0])))
            except ValueError:
                days = 14
            return self.api_activity(days)
        if path == '/admin/api/users':
            return self.api_users(query)
        if path == '/admin/api/feedback':
            return self.api_feedback(query)
        return json_response(self, 404, {'ok': False, 'error': 'not found'})

    def api_overview(self):
        connection = db_connect()
        stamp = now()
        cutoff = stamp - ONLINE_SECONDS
        online = connection.execute('SELECT COUNT(*) FROM users WHERE last_seen >= ?', (cutoff,)).fetchone()[0]
        users = connection.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        launches = connection.execute('SELECT COALESCE(SUM(launches),0) FROM users').fetchone()[0]
        preprocess = connection.execute('SELECT COALESCE(SUM(preprocesses),0) FROM users').fetchone()[0]
        active_24 = connection.execute('SELECT COUNT(*) FROM users WHERE last_seen >= ?', (stamp - 86400,)).fetchone()[0]
        active_7 = connection.execute('SELECT COUNT(*) FROM users WHERE last_seen >= ?', (stamp - 7 * 86400,)).fetchone()[0]
        events_24 = connection.execute('SELECT COUNT(*) FROM events WHERE ts >= ?', (stamp - 86400,)).fetchone()[0]
        events_7 = connection.execute('SELECT COUNT(*) FROM events WHERE ts >= ?', (stamp - 7 * 86400,)).fetchone()[0]
        feedback_total = connection.execute('SELECT COUNT(*) FROM feedback').fetchone()[0]
        feedback_new = connection.execute("SELECT COUNT(*) FROM feedback WHERE status='new'").fetchone()[0]
        gui_users = connection.execute("SELECT COUNT(*) FROM users WHERE platform LIKE 'gui/%'").fetchone()[0]
        cli_users = connection.execute("SELECT COUNT(*) FROM users WHERE platform LIKE 'cli/%'").fetchone()[0]
        versions = [dict(row) for row in connection.execute(
            "SELECT COALESCE(last_version,'—') AS version, COUNT(*) AS count FROM users GROUP BY version ORDER BY count DESC LIMIT 5").fetchall()]
        recent = [dict(row) for row in connection.execute(
            'SELECT id, last_seen, launches, preprocesses, last_version, platform FROM users ORDER BY last_seen DESC LIMIT 5').fetchall()]
        feedback_recent = [dict(row) for row in connection.execute(
            'SELECT id, user_id, message, created_at, version, platform, status FROM feedback ORDER BY created_at DESC LIMIT 4').fetchall()]
        connection.close()
        return json_response(self, 200, {
            'ok': True, 'time': stamp, 'online': online, 'users': users,
            'launches': launches, 'preprocesses': preprocess,
            'active_24h': active_24, 'active_7d': active_7,
            'events_24h': events_24, 'events_7d': events_7,
            'feedback_total': feedback_total, 'feedback_new': feedback_new,
            'gui_users': gui_users, 'cli_users': cli_users,
            'versions': versions, 'recent_users': recent,
            'recent_feedback': feedback_recent,
        })

    def api_activity(self, days):
        connection = db_connect()
        today = now() // 86400 * 86400
        start = today - (days - 1) * 86400
        rows = connection.execute(
            "SELECT CAST(ts / 86400 AS INTEGER) * 86400 AS bucket, event, COUNT(*) AS count FROM events WHERE ts >= ? GROUP BY bucket, event ORDER BY bucket",
            (start,)).fetchall()
        connection.close()
        lookup = {}
        for row in rows:
            lookup.setdefault(row['bucket'], {})[row['event']] = row['count']
        labels, launch, preprocess, total = [], [], [], []
        for i in range(days):
            bucket = start + i * 86400
            labels.append(time.strftime('%m-%d', time.localtime(bucket)))
            launch.append(lookup.get(bucket, {}).get('launch', 0))
            preprocess.append(lookup.get(bucket, {}).get('preprocess', 0))
            total.append(launch[-1] + preprocess[-1])
        return json_response(self, 200, {'ok': True, 'days': labels,
                                        'launch': launch,
                                        'preprocess': preprocess,
                                        'total': total})

    def api_users(self, query):
        search = (query.get('search') or [''])[0].strip()[:80]
        sort = (query.get('sort') or ['last_seen'])[0]
        order = {'last_seen': 'last_seen DESC', 'launches': 'launches DESC',
                 'preprocesses': 'preprocesses DESC', 'first_seen': 'first_seen ASC',
                 'id': 'id ASC'}.get(sort, 'last_seen DESC')
        try:
            page = max(1, int((query.get('page') or ['1'])[0]))
        except ValueError:
            page = 1
        try:
            limit = max(5, min(100, int((query.get('limit') or ['25'])[0])))
        except ValueError:
            limit = 25
        where = ''
        params = []
        if search:
            where = 'WHERE id LIKE ? OR last_version LIKE ? OR platform LIKE ?'
            pattern = '%' + search + '%'
            params = [pattern, pattern, pattern]
        connection = db_connect()
        total = connection.execute('SELECT COUNT(*) FROM users ' + where, params).fetchone()[0]
        rows = connection.execute(
            'SELECT id, first_seen, last_seen, launches, preprocesses, last_version, platform FROM users '
            + where + ' ORDER BY ' + order + ' LIMIT ? OFFSET ?',
            params + [limit, (page - 1) * limit]).fetchall()
        connection.close()
        cutoff = now() - ONLINE_SECONDS
        return json_response(self, 200, {'ok': True, 'total': total, 'page': page,
                                        'limit': limit, 'rows': [dict(row) for row in rows],
                                        'online_cutoff': cutoff})

    def api_feedback(self, query):
        status = (query.get('status') or [''])[0]
        where = ''
        params = []
        if status in ('new', 'read', 'archived'):
            where = 'WHERE status = ?'
            params = [status]
        connection = db_connect()
        total = connection.execute('SELECT COUNT(*) FROM feedback ' + where, params).fetchone()[0]
        rows = connection.execute(
            'SELECT id, user_id, message, created_at, version, platform, status FROM feedback '
            + where + ' ORDER BY created_at DESC LIMIT 200', params).fetchall()
        counts = {'new': 0, 'read': 0, 'archived': 0}
        for row in connection.execute('SELECT status, COUNT(*) AS count FROM feedback GROUP BY status'):
            if row['status'] in counts:
                counts[row['status']] = row['count']
        connection.close()
        return json_response(self, 200, {'ok': True, 'total': total,
                                        'counts': counts,
                                        'rows': [dict(row) for row in rows]})

    def handle_admin_api_post(self, parsed):
        if not current_session(self):
            return json_response(self, 401, {'ok': False, 'error': 'unauthorized'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if length <= 0 or length > 8192:
            return json_response(self, 400, {'ok': False, 'error': 'invalid body'})
        try:
            payload = json.loads(self.rfile.read(length).decode('utf-8', 'replace'))
            feedback_id = int(payload.get('id', 0))
        except Exception:
            return json_response(self, 400, {'ok': False, 'error': 'invalid json'})
        connection = db_connect()
        if parsed.path == '/admin/api/feedback/status':
            status = str(payload.get('status', 'new'))
            if status not in ('new', 'read', 'archived'):
                connection.close()
                return json_response(self, 400, {'ok': False, 'error': 'invalid status'})
            connection.execute('UPDATE feedback SET status=? WHERE id=?', (status, feedback_id))
        elif parsed.path == '/admin/api/feedback/delete':
            connection.execute('DELETE FROM feedback WHERE id=?', (feedback_id,))
        else:
            connection.close()
            return json_response(self, 404, {'ok': False, 'error': 'not found'})
        connection.commit()
        connection.close()
        return json_response(self, 200, {'ok': True})

    def handle_login(self):
        ip = client_ip(self)
        if too_many_failures(ip):
            return send(self, 429, render_login('尝试次数过多，请稍后再试。'))
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if length <= 0 or length > 8192:
            return send(self, 400, render_login('请求无效。'))
        body = self.rfile.read(length).decode('utf-8', 'replace')
        form = urllib.parse.parse_qs(body, keep_blank_values=True)
        password = (form.get('password') or [''])[0]
        if verify_password(password):
            token = create_session()
            cookie = '%s=%s; Path=/; Max-Age=%d; HttpOnly; Secure; SameSite=Strict' % (COOKIE_NAME, token, SESSION_SECONDS)
            return redirect(self, '/admin/', [('Set-Cookie', cookie)])
        record_failure(ip)
        return send(self, 401, render_login('密码错误。'))

    def handle_telemetry(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return send(self, 400, '{"ok":false}', 'application/json; charset=utf-8')
        raw = self.rfile.read(length).decode('utf-8', 'replace')
        try:
            payload = json.loads(raw)
        except Exception:
            return send(self, 400, '{"ok":false}', 'application/json; charset=utf-8')
        ident = str(payload.get('id', ''))[:64]
        event = str(payload.get('event', ''))
        version = str(payload.get('version', ''))[:32]
        platform = str(payload.get('platform', ''))[:32]
        product = str(payload.get('product', ''))[:16]
        if len(ident) < 8 or not all(ch.isalnum() or ch in '-_' for ch in ident):
            return send(self, 400, '{"ok":false}', 'application/json; charset=utf-8')
        if event not in ('launch', 'preprocess'):
            return send(self, 400, '{"ok":false}', 'application/json; charset=utf-8')
        stamp = now()
        with DB_LOCK:
            connection = db_connect()
            connection.execute('INSERT OR IGNORE INTO users (id, first_seen, last_seen, launches, preprocesses) VALUES (?, ?, ?, 0, 0)', (ident, stamp, stamp))
            if event == 'launch':
                connection.execute('UPDATE users SET last_seen=?, launches=launches+1, last_version=?, platform=? WHERE id=?', (stamp, version, product + '/' + platform, ident))
            else:
                connection.execute('UPDATE users SET last_seen=?, preprocesses=preprocesses+1, last_version=?, platform=? WHERE id=?', (stamp, version, product + '/' + platform, ident))
            connection.execute('INSERT INTO events (user_id, event, ts) VALUES (?, ?, ?)', (ident, event, stamp))
            connection.commit()
            connection.close()
        return send(self, 204, b'', 'text/plain; charset=utf-8')

    def handle_feedback(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return send(self, 400, '{"ok":false}', 'application/json; charset=utf-8')
        raw = self.rfile.read(length).decode('utf-8', 'replace')
        try:
            payload = json.loads(raw)
        except Exception:
            return send(self, 400, '{"ok":false}', 'application/json; charset=utf-8')
        ident = str(payload.get('id', ''))[:64]
        message = str(payload.get('message', '')).strip()
        version = str(payload.get('version', ''))[:32]
        platform = str(payload.get('platform', ''))[:32]
        if len(ident) < 8 or not all(ch.isalnum() or ch in '-_' for ch in ident):
            return send(self, 400, '{"ok":false}', 'application/json; charset=utf-8')
        if not message or len(message) > 4000:
            return send(self, 400, '{"ok":false}', 'application/json; charset=utf-8')
        stamp = now()
        with DB_LOCK:
            connection = db_connect()
            connection.execute('INSERT INTO feedback (user_id, message, created_at, version, platform) VALUES (?, ?, ?, ?, ?)', (ident, message, stamp, version, 'gui/' + platform))
            connection.commit()
            connection.close()
        return send(self, 204, b'', 'text/plain; charset=utf-8')


class ThreadedServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    global CONFIG
    CONFIG = load_config()
    init_db()
    server = ThreadedServer(('127.0.0.1', 8787), Handler)
    sys.stderr.write('CrucibleCpp admin listening on 127.0.0.1:8787\n')
    server.serve_forever()


if __name__ == '__main__':
    main()
