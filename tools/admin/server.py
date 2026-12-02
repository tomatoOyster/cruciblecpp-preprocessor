#!/usr/bin/env python3
# CrucibleCpp admin/telemetry service.
# Console v3
# Python 3.5 compatible; standard library only.
import base64
import binascii
import csv
import hashlib
import io
import identity as identity_store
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
ANNOUNCEMENT_PATH = '/www/wwwroot/hfsdr.cn/announcement.ini'
POLICY_PATH = '/www/wwwroot/hfsdr.cn/updates/policy.ini'
ANNOUNCEMENT_BACKUP = '/var/lib/cruciblecpp-admin/announcement.ini.bak'
POLICY_BACKUP = '/var/lib/cruciblecpp-admin/policy.ini.bak'
START_TIME = int(time.time())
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
    connection.execute('''CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        expires INTEGER NOT NULL
    )''')
    try:
        connection.execute("ALTER TABLE feedback ADD COLUMN status TEXT NOT NULL DEFAULT 'new'")
    except sqlite3.OperationalError:
        pass
    connection.execute('CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback(created_at)')
    connection.execute('CREATE INDEX IF NOT EXISTS idx_feedback_status ON feedback(status)')
    connection.execute('CREATE INDEX IF NOT EXISTS idx_users_seen ON users(last_seen)')
    connection.execute('CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)')
    identity_store.init(connection)
    connection.commit()
    connection.close()


def _ini_escape(value):
    return str(value).replace('\\', '\\\\').replace('\n', '\\n').replace('\r', '')


def _ini_unescape(value):
    result = []
    i = 0
    while i < len(value):
        if value[i] == '\\' and i + 1 < len(value):
            nxt = value[i + 1]
            if nxt == 'n':
                result.append('\n')
            elif nxt == '\\':
                result.append('\\')
            else:
                result.append(nxt)
            i += 2
        else:
            result.append(value[i])
            i += 1
    return ''.join(result)


def read_announcement():
    data = {'enabled': '1', 'id': '', 'title': '', 'body': '', 'link': '', 'link_text': ''}
    try:
        with open(ANNOUNCEMENT_PATH, 'r', encoding='utf-8') as handle:
            for line in handle:
                line = line.strip()
                if not line or line.startswith(';') or line.startswith('#'):
                    continue
                if line.startswith('['):
                    continue
                if '=' not in line:
                    continue
                key, value = line.split('=', 1)
                key = key.strip()
                if key in data:
                    data[key] = _ini_unescape(value.strip())
    except OSError:
        pass
    return data


def write_announcement(data):
    lines = ['[announcement]']
    for key in ('enabled', 'id', 'title', 'body', 'link', 'link_text'):
        lines.append(key + '=' + _ini_escape(data.get(key, '')))
    content = '\n'.join(lines) + '\n'
    backup = ANNOUNCEMENT_BACKUP
    try:
        if os.path.exists(ANNOUNCEMENT_PATH):
            with open(ANNOUNCEMENT_PATH, 'r', encoding='utf-8') as source:
                old = source.read()
            with open(backup, 'w', encoding='utf-8') as target:
                target.write(old)
        temporary = ANNOUNCEMENT_PATH + '.tmp'
        with open(temporary, 'w', encoding='utf-8') as handle:
            handle.write(content)
        os.replace(temporary, ANNOUNCEMENT_PATH)
    except OSError as error:
        raise RuntimeError(str(error))


POLICY_KEYS = ('enabled', 'force', 'target_version', 'min_version', 'message',
               'gui_url', 'gui_sha256', 'cli_url', 'cli_sha256')


def read_policy():
    data = {key: '' for key in POLICY_KEYS}
    data['enabled'] = '1'
    data['force'] = '0'
    try:
        with open(POLICY_PATH, 'r', encoding='utf-8') as handle:
            for line in handle:
                line = line.strip()
                if not line or line.startswith(';') or line.startswith('#') or line.startswith('['):
                    continue
                if '=' not in line:
                    continue
                key, value = line.split('=', 1)
                key = key.strip()
                if key in data:
                    data[key] = _ini_unescape(value.strip())
    except OSError:
        pass
    return data


def write_policy(data):
    lines = ['[policy]']
    for key in POLICY_KEYS:
        lines.append(key + '=' + _ini_escape(data.get(key, '')))
    content = '\n'.join(lines) + '\n'
    backup = POLICY_BACKUP
    try:
        if os.path.exists(POLICY_PATH):
            with open(POLICY_PATH, 'r', encoding='utf-8') as source:
                old = source.read()
            with open(backup, 'w', encoding='utf-8') as target:
                target.write(old)
        temporary = POLICY_PATH + '.tmp'
        with open(temporary, 'w', encoding='utf-8') as handle:
            handle.write(content)
        os.replace(temporary, POLICY_PATH)
    except OSError as error:
        raise RuntimeError(str(error))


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
        connection = db_connect()
        row = connection.execute(
            'SELECT token, expires FROM sessions WHERE token=?', (token,)).fetchone()
        if not row or row['expires'] < time.time():
            if row:
                connection.execute('DELETE FROM sessions WHERE token=?', (token,))
                connection.commit()
            connection.close()
            return None
        connection.close()
        return {'expires': row['expires']}


def create_session():
    token = binascii.hexlify(os.urandom(32)).decode('ascii')
    expires = int(time.time()) + SESSION_SECONDS
    with DB_LOCK:
        connection = db_connect()
        connection.execute('DELETE FROM sessions WHERE expires < ?', (int(time.time()),))
        connection.execute('INSERT INTO sessions (token, expires) VALUES (?, ?)',
                           (token, expires))
        connection.commit()
        connection.close()
    return token


def drop_session(handler):
    token = parse_cookie(handler)
    if token:
        with DB_LOCK:
            connection = db_connect()
            connection.execute('DELETE FROM sessions WHERE token=?', (token,))
            connection.commit()
            connection.close()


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
                json.dumps(payload, ensure_ascii=False, separators=(',', ':')),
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
:root { --bg:#ffffff; --panel:#ffffff; --line:#dddddd; --text:#111111; --muted:#666666; --accent:#111111; --accent2:#777777; --danger:#111111; }
* { box-sizing:border-box; }
body {
  margin:0; min-height:100vh; display:grid; place-items:center; color:var(--text);
  background:#ffffff;
  font:14px/1.5 "Segoe UI",system-ui,-apple-system,sans-serif;
}
.shell {
  width:min(960px,calc(100% - 32px)); display:grid; grid-template-columns:1.1fr .9fr;
  border:1px solid var(--line); border-radius:22px; overflow:hidden;
  box-shadow:0 18px 55px rgba(0,0,0,.08); background:#ffffff;
}
.brandside { padding:46px 44px; background:#fafafa; border-right:1px solid #eeeeee; position:relative; overflow:hidden; }
.brandside:after { display:none; }
.logo { width:48px; height:48px; border-radius:13px; display:grid; place-items:center; background:#ffffff; color:#111111; border:1px solid #111111; font-weight:900; font-size:21px; }
.brandside h1 { margin:22px 0 8px; font-size:30px; letter-spacing:-.7px; }
.brandside p { margin:0; color:var(--muted); max-width:360px; }
.features { list-style:none; padding:0; margin:32px 0 0; display:grid; gap:13px; position:relative; z-index:1; }
.features li { display:flex; gap:10px; align-items:flex-start; color:#666666; font-size:13px; }
.features i { width:7px; height:7px; border-radius:50%; background:var(--accent); margin-top:7px; box-shadow:0 0 10px rgba(53,224,191,.7); }
.logincard { padding:48px 42px; display:flex; flex-direction:column; justify-content:center; background:#ffffff; }
.logincard .eyebrow { color:#555555; font-size:10px; letter-spacing:2px; text-transform:uppercase; }
.logincard h2 { margin:8px 0 5px; font-size:23px; }
.logincard .sub { color:var(--muted); font-size:12px; margin-bottom:27px; }
label { display:block; color:var(--muted); font-size:12px; margin-bottom:7px; }
input { width:100%; padding:13px 14px; border-radius:10px; border:1px solid #cccccc; background:#ffffff; color:#111111; outline:none; font-size:16px; }
input:focus { border-color:#111111; box-shadow:none; }
button { margin-top:17px; width:100%; padding:13px; border:0; border-radius:10px; background:#111111; color:#ffffff; font-weight:800; font-size:14px; cursor:pointer; }
button:hover { background:#333333; }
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
body[data-theme="ocean"] { --bg:#04101d; --bg2:#08182a; --panel:#0a1d2f; --panel2:#0d243a; --line:rgba(96,180,240,.18); --text:#eef8ff; --muted:#91b0c6; --accent:#4cc9ff; --accent2:#7cf5d0; --gold:#ffd27a; }
body[data-theme="ember"] { --bg:#170b08; --bg2:#24100b; --panel:#2a120c; --panel2:#351811; --line:rgba(255,150,90,.19); --text:#fff3e8; --muted:#c2a394; --accent:#ff9a5c; --accent2:#ffd166; --gold:#ffd166; }
body[data-theme="violet"] { --bg:#0d0817; --bg2:#160c24; --panel:#1b102b; --panel2:#241437; --line:rgba(180,140,255,.19); --text:#f7f0ff; --muted:#b4a1c9; --accent:#b88cff; --accent2:#6ee7ff; --gold:#f7c6ff; }
body[data-theme="forest"] { --bg:#07140c; --bg2:#0a1d12; --panel:#0c2417; --panel2:#10301f; --line:rgba(184,242,94,.18); --text:#f0faea; --muted:#9db7a1; --accent:#b8f25e; --accent2:#4ce0b8; --gold:#f2c75c; }
body[data-theme="light"] { --bg:#eef5f1; --bg2:#f7fbf8; --panel:#ffffff; --panel2:#e8f1ec; --line:rgba(7,59,58,.14); --text:#0b2b26; --muted:#5c756e; --accent:#087f78; --accent2:#6b9f3f; --gold:#a06a00; }
body[data-theme="white"] { --bg:#ffffff; --bg2:#ffffff; --panel:#ffffff; --panel2:#fafafa; --line:#dddddd; --text:#111111; --muted:#666666; --accent:#111111; --accent2:#777777; --gold:#111111; --danger:#111111; background:#ffffff; }
body[data-theme="white"] .sidebar { background:#ffffff; border-right-color:#dddddd; }
body[data-theme="white"] .topbar { background:#ffffff; border-bottom-color:#dddddd; }
body[data-theme="white"] .kpi, body[data-theme="white"] .panel { background:#ffffff; box-shadow:none; }
body[data-theme="white"] .kpi:after { background:transparent; }
body[data-theme="white"] .logo { background:#ffffff; color:#111111; border:1px solid #111111; box-shadow:none; }
body[data-theme="white"] .nav button.active { color:#111111; background:#f1f1f1; border:1px solid #dddddd; }
body[data-theme="white"] .nav button.active .ico { opacity:1; }
body[data-theme="white"] .btn, body[data-theme="white"] .logout, body[data-theme="white"] .theme-select { background:#ffffff; color:#111111; border-color:#cccccc; }
body[data-theme="white"] .btn.primary { background:#ffffff; color:#111111; border:1px solid #111111; font-weight:700; }
body[data-theme="white"] .btn:hover { border-color:#111111; color:#111111; }
body[data-theme="white"] .btn.danger { color:#111111; }
body[data-theme="white"] .toolbar input, body[data-theme="white"] .toolbar select, body[data-theme="white"] .form-body input[type=text], body[data-theme="white"] .form-body input:not([type]), body[data-theme="white"] .form-body textarea { background:#ffffff; color:#111111; border-color:#cccccc; }
body[data-theme="white"] .form-body input:focus, body[data-theme="white"] .form-body textarea:focus, body[data-theme="white"] .toolbar input:focus { border-color:#111111; box-shadow:none; }
body[data-theme="white"] th { background:#fafafa; color:#555555; }
body[data-theme="white"] tr:hover td { background:#fafafa; }
body[data-theme="white"] .fb, body[data-theme="white"] .online-row, body[data-theme="white"] .event-row, body[data-theme="white"] .system-row { border-color:#eeeeee; }
body[data-theme="white"] .version-row .bar { background:#eeeeee; }
body[data-theme="white"] .version-row .bar i { background:#111111; }
body[data-theme="white"] .online-row .dot, body[data-theme="white"] .live i { background:#111111; box-shadow:none; animation:none; }
body[data-theme="white"] .pill, body[data-theme="white"] .pill.on, body[data-theme="white"] .pill.gold { color:#111111; border-color:#cccccc; background:#ffffff; }
body[data-theme="white"] .filters button.active { background:#111111; color:#ffffff; border-color:#111111; }
body[data-theme="white"] .policy-banner { border-color:#dddddd; background:#fafafa; }
body[data-theme="white"] .policy-banner b, body[data-theme="white"] .fb-meta, body[data-theme="white"] .kpi .s { color:#555555; }
body[data-theme="white"] .drawer { background:#ffffff; border-left-color:#dddddd; }
body[data-theme="white"] .drawer-head { border-bottom-color:#dddddd; }
body[data-theme="white"] .detail-cell { background:#ffffff; border-color:#dddddd; }
body[data-theme="white"] .drawer-fb { border-color:#dddddd; }
body[data-theme="white"] .toast { background:#ffffff; color:#111111; border-color:#cccccc; box-shadow:0 10px 30px rgba(0,0,0,.12); }
body[data-theme="white"] .theme-select option { background:#ffffff; color:#111111; }
body[data-theme="white"] .chart-legend i { background:#111111 !important; }
body[data-theme="light"] .sidebar { background:linear-gradient(180deg,#e5f1eb,#dcebe4); }
body[data-theme="light"] .topbar { background:rgba(247,251,248,.8); }
body[data-theme="light"] .kpi, body[data-theme="light"] .panel { background:linear-gradient(145deg,#ffffff,#f2f8f4); }
body[data-theme="light"] .nav button.active { color:#fff; }
body[data-theme="light"] .toolbar input, body[data-theme="light"] .toolbar select { background:#fff; color:var(--text); }
body[data-theme="light"] th { background:rgba(7,59,58,.04); }
body[data-theme="light"] .logout { color:var(--muted); }
.theme-select { background:var(--panel); color:var(--text); border:1px solid var(--line); border-radius:8px; padding:7px 8px; font-size:11px; cursor:pointer; }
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
.version-list, .system-list { padding:15px 17px; display:flex; flex-direction:column; gap:11px; }
.version-row { display:flex; align-items:center; gap:10px; font-size:11px; }
.version-row .vname { width:58px; color:var(--muted); font-family:Consolas,monospace; }
.version-row .bar { flex:1; height:6px; border-radius:5px; background:rgba(143,181,172,.12); overflow:hidden; }
.version-row .bar i { display:block; height:100%; border-radius:5px; background:linear-gradient(90deg,var(--accent),var(--accent2)); }
.version-row .count { width:25px; text-align:right; color:var(--muted); }
.system-row { display:flex; justify-content:space-between; color:var(--muted); font-size:11px; border-bottom:1px solid rgba(89,184,167,.08); padding-bottom:8px; }
.system-row:last-child { border-bottom:0; padding-bottom:0; }
.system-row b { color:var(--text); font-weight:600; }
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
.policy-banner { display:flex; flex-direction:column; gap:3px; border:1px solid rgba(242,199,92,.28); background:rgba(242,199,92,.06); border-radius:10px; padding:12px 14px; margin-bottom:14px; }
.policy-banner b { color:var(--gold); font-size:12px; }
.policy-banner span { color:var(--muted); font-size:11px; }
.form-body { padding:18px; }
.form-body label { display:block; color:var(--muted); font-size:11px; }
.form-body input[type=text], .form-body input:not([type]), .form-body textarea {
  width:100%; margin-top:6px; background:#071b18; border:1px solid var(--line); color:var(--text);
  border-radius:8px; padding:10px 11px; outline:none; resize:vertical;
}
.form-body textarea { min-height:160px; line-height:1.6; }
.form-body input:focus, .form-body textarea:focus { border-color:rgba(53,224,191,.65); }
.form-grid { display:grid; grid-template-columns:1fr 1fr; gap:13px; margin:14px 0; }
.form-grid label:first-child, .form-grid label:nth-child(3) { grid-column:span 1; }
.form-body > label:last-of-type { margin-top:4px; }
.check { display:flex !important; align-items:center; gap:8px; color:var(--text) !important; font-size:12px !important; }
.check input { width:auto !important; margin:0 !important; }
.form-actions { display:flex; align-items:center; gap:13px; margin-top:15px; }
.form-note { color:var(--muted); font-size:10px; margin:13px 0 0; }
.drawer-mask { position:fixed; inset:0; background:rgba(0,0,0,.5); opacity:0; pointer-events:none; transition:.25s; z-index:30; }
.drawer-mask.open { opacity:1; pointer-events:auto; }
.drawer {
  position:fixed; top:0; right:0; width:min(560px,100%); height:100vh; z-index:31;
  background:linear-gradient(180deg,var(--panel),var(--bg)); border-left:1px solid var(--line);
  transform:translateX(105%); transition:.28s; display:flex; flex-direction:column; box-shadow:-20px 0 70px rgba(0,0,0,.4);
}
.drawer.open { transform:none; }
.drawer-head { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:18px 20px; border-bottom:1px solid var(--line); }
.drawer-head h2 { margin:0; font-size:15px; }
.drawer-head span { color:var(--muted); font-size:11px; }
.drawer-body { overflow:auto; padding:18px 20px 40px; }
.detail-grid { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:18px; }
.detail-cell { background:rgba(53,224,191,.04); border:1px solid var(--line); border-radius:10px; padding:11px 12px; }
.detail-cell .k { color:var(--muted); font-size:10px; text-transform:uppercase; letter-spacing:.7px; }
.detail-cell .v { font-size:15px; font-weight:700; margin-top:4px; word-break:break-all; }
.drawer-section { margin-top:18px; }
.drawer-section h3 { font-size:11px; color:var(--muted); letter-spacing:1px; text-transform:uppercase; margin:0 0 8px; }
.event-row { display:flex; gap:10px; padding:8px 0; border-bottom:1px solid rgba(89,184,167,.08); font-size:11px; color:var(--muted); }
.event-row b { color:var(--accent); font-weight:600; min-width:70px; }
.drawer-fb { border:1px solid var(--line); border-radius:9px; padding:10px 12px; margin-bottom:8px; font-size:12px; white-space:pre-wrap; }
.drawer-fb .meta { color:var(--muted); font-size:10px; margin-bottom:6px; }
.admin-box { border:1px solid var(--line); border-radius:10px; padding:12px; display:flex; flex-direction:column; gap:9px; }
.admin-box label { color:var(--muted); font-size:10px; display:flex; flex-direction:column; gap:4px; }
.admin-box input, .admin-box select, .admin-box textarea { background:var(--panel2); color:var(--text); border:1px solid var(--line); border-radius:7px; padding:8px 9px; font-size:12px; outline:none; }
.admin-box textarea { min-height:64px; resize:vertical; }
.admin-row { display:flex; gap:8px; flex-wrap:wrap; }
.admin-row .btn { flex:1; min-width:100px; justify-content:center; }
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
<body data-theme="white">
<div class="shell">
  <aside class="sidebar" id="sidebar">
    <div class="brand"><div class="logo">C</div><div><b>CrucibleCpp</b><small>Control Center</small></div></div>
    <div class="nav-label">Workspace</div>
    <div class="nav">
      <button data-view="overview" class="active"><span class="ico">◈</span>概览</button>
      <button data-view="users"><span class="ico">◎</span>用户</button>
      <button data-view="feedback"><span class="ico">✦</span>意见反馈<span id="fbBadge" class="pill gold" style="margin-left:auto;display:none"></span></button>
      <button data-view="requests"><span class="ico">⇄</span>身份申请<span id="reqBadge" class="pill gold" style="margin-left:auto;display:none"></span></button>
      <button data-view="appeals"><span class="ico">⚑</span>封禁申诉<span id="appealBadge" class="pill gold" style="margin-left:auto;display:none"></span></button>
      <button data-view="announcement"><span class="ico">◉</span>公告</button>
      <button data-view="policy"><span class="ico">⇧</span>版本控制</button>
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
        <select class="theme-select" id="themeSelect" aria-label="主题颜色">
          <option value="midnight">Midnight</option>
          <option value="ocean">Ocean</option>
          <option value="ember">Ember</option>
          <option value="violet">Violet</option>
          <option value="forest">Forest</option>
          <option value="light">Light</option>
          <option value="white">纯白</option>
        </select>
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
            <div class="panel-head"><h2>活动趋势</h2><span>事件趋势 <select class="theme-select" id="chartDays"><option value="7">7 天</option><option value="14" selected>14 天</option><option value="30">30 天</option></select></span></div>
            <div class="chart-wrap"><svg id="activityChart" viewBox="0 0 760 260" preserveAspectRatio="none"></svg></div>
            <div class="chart-legend"><span><i style="background:#35e0bf"></i>预处理</span><span><i style="background:#b8f25e"></i>启动</span></div>
          </div>
          <div class="panel">
            <div class="panel-head"><h2>最近活跃用户</h2><span>按最后活跃排序</span></div>
            <div class="online-list" id="recentUsers"></div>
          </div>
        </div>
        <div class="grid2">
          <div class="panel">
            <div class="panel-head"><h2>版本分布</h2><span>按最后上报版本</span></div>
            <div class="version-list" id="versionList"></div>
          </div>
          <div class="panel">
            <div class="panel-head"><h2>系统状态</h2><span>服务端实时信息</span></div>
            <div class="system-list" id="systemInfo"></div>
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
            <a class="btn" href="/admin/export/users.csv">导出 CSV</a>
            <span id="userTotal" style="color:var(--muted);font-size:11px;margin-left:auto"></span>
          </div>
          <div id="usersTable"></div>
          <div class="pager"><span id="userPageInfo">—</span><div class="btns"><button class="btn" id="userPrev">上一页</button><button class="btn" id="userNext">下一页</button></div></div>
        </div>
      </section>
      <section class="view" id="view-requests" hidden>
        <div class="panel">
          <div class="filters">
            <button data-req-status="pending" class="active">待审批</button>
            <button data-req-status="approved">已同意</button>
            <button data-req-status="rejected">已拒绝</button>
            <button data-req-status="">全部</button>
            <button class="btn" id="reqRefresh" style="margin-left:auto">刷新</button>
          </div>
          <div id="requestsTable"></div>
        </div>
      </section>
      <section class="view" id="view-appeals" hidden>
        <div class="panel">
          <div class="filters">
            <button data-appeal-status="pending" class="active">待审批</button>
            <button data-appeal-status="approved">已同意</button>
            <button data-appeal-status="rejected">已拒绝</button>
            <button data-appeal-status="">全部</button>
            <button class="btn" id="appealRefresh" style="margin-left:auto">刷新</button>
          </div>
          <div id="appealsTable"></div>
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
            <a class="btn" href="/admin/export/feedback.csv">导出 CSV</a>
          </div>
          <div class="feedback-list" id="feedbackList"></div>
        </div>
      </section>
      <section class="view" id="view-announcement" hidden>
        <div class="panel">
          <div class="panel-head"><h2>公告管理</h2><span>保存后客户端下次拉取生效</span></div>
          <div class="form-body">
            <label class="check"><input type="checkbox" id="annEnabled" checked> 启用公告</label>
            <div class="form-grid">
              <label>公告 ID<input id="annId" placeholder="留空自动生成"></label>
              <label>链接文字<input id="annLinkText" placeholder="查看详情"></label>
              <label>标题<input id="annTitle" placeholder="公告标题"></label>
              <label>链接<input id="annLink" placeholder="https://..."></label>
            </div>
            <label>正文<textarea id="annBody" rows="9" placeholder="公告正文，支持换行"></textarea></label>
            <div class="form-actions"><button class="btn primary" id="annSave">保存公告</button><span id="annStatus" class="muted"></span></div>
            <p class="form-note">保存前会自动在服务器上保留一份 <code>announcement.ini.bak</code>。</p>
          </div>
        </div>
      </section>
      <section class="view" id="view-policy" hidden>
        <div class="panel">
          <div class="panel-head"><h2>强制版本控制</h2><span>客户端启动时读取 policy.ini</span></div>
          <div class="form-body">
            <div class="policy-banner"><b>强制模式</b><span>开启后，版本不匹配的客户端只能更新或退出；忽略“自动版本检查”设置。</span></div>
            <label class="check"><input type="checkbox" id="polForce"> 启用强制更新</label>
            <label class="check"><input type="checkbox" id="polEnabled" checked> 启用策略文件</label>
            <div class="form-grid">
              <label>目标版本<input id="polTarget" placeholder="3.1.4"></label>
              <label>最低版本<input id="polMin" placeholder="3.1.3"></label>
              <label>GUI 下载地址<input id="polGuiUrl" placeholder="https://.../cruciblecpp-gui.exe"></label>
              <label>GUI SHA-256<input id="polGuiSha" placeholder="64 位 hex"></label>
              <label>CLI 下载地址<input id="polCliUrl" placeholder="https://.../cruciblecpp-preprocessor.exe"></label>
              <label>CLI SHA-256<input id="polCliSha" placeholder="64 位 hex"></label>
            </div>
            <label>强制提示<textarea id="polMessage" rows="4" placeholder="本版本已停止使用，请更新后继续。"></textarea></label>
            <div class="form-actions"><button class="btn primary" id="polSave">保存策略</button><span id="polStatus" class="muted"></span></div>
            <p class="form-note">策略写入 <code>/updates/policy.ini</code>，并保留 <code>.bak</code>。强制模式要求目标版本、GUI/CLI 地址和 SHA-256 均填写。</p>
          </div>
        </div>
      </section>
    </div>
  </div>
</div>
<div class="drawer-mask" id="drawerMask"></div>
<aside class="drawer" id="userDrawer">
  <div class="drawer-head"><div><h2 id="drawerTitle">用户详情</h2><span id="drawerSub">匿名安装</span></div><button class="btn" id="drawerClose">关闭</button></div>
  <div class="drawer-body" id="drawerBody"></div>
</aside>
<div class="toast" id="toast"></div>
<script>
const $ = (s) => document.querySelector(s);
const state = { view: 'overview', userPage: 1, userSearch: '', userSort: 'last_seen', feedbackStatus: '', activity: null };
function applyTheme(name) {
  document.body.dataset.theme = name || 'midnight';
  try { localStorage.setItem('cc-theme', document.body.dataset.theme); } catch (e) {}
  $('#themeSelect').value = document.body.dataset.theme;
  if (state.activity) drawChart(state.activity);
}
const savedTheme = (() => { try { return localStorage.getItem('cc-theme') || 'white'; } catch (e) { return 'white'; } })();
const esc = (v) => String(v == null ? '' : v).replace(/[&<>"]/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function toLocalInput(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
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
  const titles = {overview:['概览','Campaign telemetry & feedback overview'], users:['用户','Anonymous installations & usage'], feedback:['意见反馈','Read and triage user feedback'], requests:['身份申请','Approve random-ID changes'], appeals:['封禁申诉','Review ban appeals'], announcement:['公告管理','Publish the client announcement'], policy:['版本控制','Force client versions and updates']};
  $('#pageTitle').textContent = titles[view][0];
  $('#pageSub').textContent = titles[view][1];
  if (view === 'overview') loadOverview();
  if (view === 'users') loadUsers();
  if (view === 'feedback') loadFeedback();
  if (view === 'requests') loadRequests();
  if (view === 'appeals') loadAppeals();
  if (view === 'announcement') loadAnnouncement();
  if (view === 'policy') loadPolicy();
  $('#sidebar').classList.remove('open');
}
document.querySelectorAll('.nav button').forEach((b) => b.addEventListener('click', () => setView(b.dataset.view)));
$('#menuBtn').addEventListener('click', () => $('#sidebar').classList.toggle('open'));

function drawChart(a) {
  state.activity = a;
  const svg = $('#activityChart');
  const style = getComputedStyle(document.body);
  const accent = (style.getPropertyValue('--accent') || '#35e0bf').trim();
  const accent2 = (style.getPropertyValue('--accent2') || '#b8f25e').trim();
  const muted = (style.getPropertyValue('--muted') || '#8fb5ac').trim();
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
    ? '<text x="' + x(i) + '" y="' + (H - 7) + '" fill="' + muted + '" opacity=".8" font-size="10" text-anchor="middle">' + esc(d) + '</text>' : '').join('');
  const dots = a.total.map((v, i) => '<circle cx="' + x(i) + '" cy="' + y(v) + '" r="2.5" fill="' + accent + '"><title>' + esc(a.days[i]) + ': ' + v + '</title></circle>').join('');
  svg.innerHTML = '<defs><linearGradient id="areaFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + accent + '" stop-opacity=".22"/><stop offset="1" stop-color="' + accent + '" stop-opacity="0"/></linearGradient></defs>' +
    grid + '<path d="' + area + '" fill="url(#areaFill)"/>' +
    '<path d="' + line(a.launch) + '" fill="none" stroke="' + accent2 + '" stroke-width="1.6" stroke-dasharray="4 5" opacity=".85"/>' +
    '<path d="' + line(a.preprocess) + '" fill="none" stroke="' + accent + '" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>' +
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
    const reqBadge = $('#reqBadge');
    reqBadge.textContent = d.pending_requests || '';
    reqBadge.style.display = d.pending_requests ? 'inline-flex' : 'none';
    const appealBadge = $('#appealBadge');
    appealBadge.textContent = d.pending_appeals || '';
    appealBadge.style.display = d.pending_appeals ? 'inline-flex' : 'none';
    const maxVersion = Math.max(1, ...(d.versions || []).map((v) => v.count));
    $('#versionList').innerHTML = d.versions.length ? d.versions.map((v) =>
      '<div class="version-row"><span class="vname">' + esc(v.version) + '</span><span class="bar"><i style="width:' + Math.max(3, v.count * 100 / maxVersion) + '%"></i></span><span class="count">' + v.count + '</span></div>'
    ).join('') : '<div class="empty">暂无版本数据</div>';
    const uptime = d.uptime || 0;
    const uptimeText = uptime > 86400 ? Math.floor(uptime / 86400) + 'd ' + Math.floor((uptime % 86400) / 3600) + 'h' : Math.floor(uptime / 3600) + 'h ' + Math.floor((uptime % 3600) / 60) + 'm';
    $('#systemInfo').innerHTML =
      '<div class="system-row"><span>今日启动 / 预处理</span><b>' + d.today_launches + ' / ' + d.today_preprocess + '</b></div>' +
      '<div class="system-row"><span>24h / 7d 事件</span><b>' + d.events_24h + ' / ' + d.events_7d + '</b></div>' +
      '<div class="system-row"><span>反馈状态</span><b>待处理 ' + d.feedback_new + ' · 已读 ' + d.feedback_read + ' · 归档 ' + d.feedback_archived + '</b></div>' +
      '<div class="system-row"><span>数据库大小</span><b>' + (d.db_size / 1024).toFixed(1) + ' KB</b></div>' +
      '<div class="system-row"><span>服务运行时间</span><b>' + uptimeText + '</b></div>';
    const users = $('#recentUsers');
    users.innerHTML = d.recent_users.length ? d.recent_users.map((u) =>
      '<div class="online-row"><span class="dot"></span><span class="id">' + esc(u.id.slice(0, 12)) + '</span><span class="meta">' + fmt(u.last_seen) + '</span></div>'
    ).join('') : '<div class="empty">暂无用户数据</div>';
    const fb = $('#recentFeedback');
    fb.innerHTML = d.recent_feedback.length ? d.recent_feedback.map((f) =>
      '<div class="fb"><div class="fb-top"><span class="pill ' + (f.status === 'new' ? 'gold' : '') + '">' + esc(f.status) + '</span><span class="fb-meta">' + esc(f.user_id.slice(0, 12)) + ' · ' + fmt(f.created_at) + '</span></div><div class="fb-msg">' + esc(f.message) + '</div></div>'
    ).join('') : '<div class="empty">还没有用户提交反馈</div>';
    $('#recentFeedbackCount').textContent = d.feedback_new + ' 条待处理';
    const a = await api('/admin/api/activity?days=' + ($('#chartDays').value || 14));
    drawChart(a);
  } catch (e) { toast('加载概览失败'); }
}
async function loadUsers() {
  try {
    const q = new URLSearchParams({search: state.userSearch, sort: state.userSort, page: state.userPage, limit: 25});
    const d = await api('/admin/api/users?' + q.toString());
    state.userPage = d.page;
    $('#userTotal').textContent = '共 ' + d.total + ' 位用户';
    $('#usersTable').innerHTML = d.rows.length ? '<table><thead><tr><th>用户名</th><th>匿名 ID</th><th>最后活跃</th><th>启动</th><th>预处理</th><th>版本</th><th>平台</th><th>封禁</th><th>状态</th></tr></thead><tbody>' +
      d.rows.map((u) => '<tr data-user="' + esc(u.id) + '" style="cursor:pointer"><td>' + esc(u.username || '—') + '</td><td class="mono" title="' + esc(u.id) + '">' + esc(u.id.slice(0, 12)) + '</td><td class="muted">' + fmt(u.last_seen) + '</td><td class="num">' + u.launches + '</td><td class="num">' + u.preprocesses + '</td><td>' + esc(u.last_version || '—') + '</td><td class="muted">' + esc(u.platform || '—') + '</td><td>' + (u.ban_scope && u.ban_scope !== 'none' ? '<span class="pill gold">' + esc(u.ban_scope === 'all' ? '全部' : 'GUI') + '</span>' : '—') + '</td><td><span class="pill ' + (u.last_seen >= d.online_cutoff ? 'on' : '') + '">' + (u.last_seen >= d.online_cutoff ? '在线' : '离线') + '</span></td></tr>').join('') + '</tbody></table>' :
      '<div class="empty">没有匹配用户</div>';
    document.querySelectorAll('#usersTable [data-user]').forEach((row) => row.addEventListener('click', () => openUser(row.dataset.user)));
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
async function openUser(id) {
  try {
    const d = await api('/admin/api/user?id=' + encodeURIComponent(id));
    const u = d.user;
    $('#drawerTitle').textContent = id.slice(0, 12);
    $('#drawerSub').textContent = u.platform || 'anonymous installation';
    const events = d.events.length ? d.events.map((e) =>
      '<div class="event-row"><b>' + esc(e.event) + '</b><span>' + fmt(e.ts) + '</span></div>').join('') : '<div class="empty" style="padding:12px 0">暂无事件</div>';
    const feedback = d.feedback.length ? d.feedback.map((f) =>
      '<div class="drawer-fb"><div class="meta">' + fmt(f.created_at) + ' · ' + esc(f.status) + '</div>' + esc(f.message) + '</div>').join('') : '<div class="empty" style="padding:12px 0">暂无反馈</div>';
    $('#drawerBody').innerHTML =
      '<div class="detail-grid">' +
      '<div class="detail-cell"><div class="k">启动次数</div><div class="v">' + u.launches + '</div></div>' +
      '<div class="detail-cell"><div class="k">预处理次数</div><div class="v">' + u.preprocesses + '</div></div>' +
      '<div class="detail-cell"><div class="k">首次出现</div><div class="v" style="font-size:11px">' + fmt(u.first_seen) + '</div></div>' +
      '<div class="detail-cell"><div class="k">最后活跃</div><div class="v" style="font-size:11px">' + fmt(u.last_seen) + '</div></div>' +
      '<div class="detail-cell"><div class="k">用户名</div><div class="v" style="font-size:12px">' + esc(u.username || '—') + '</div></div>' +
      '<div class="detail-cell"><div class="k">版本</div><div class="v" style="font-size:12px">' + esc(u.last_version || '—') + '</div></div>' +
      '<div class="detail-cell"><div class="k">匿名 ID</div><div class="v" style="font-size:10px">' + esc(u.id) + '</div></div>' +
      '</div>' +
      '<div class="drawer-section"><h3>管理操作</h3>' +
      '<div class="admin-box">' +
      '<label>强制修改用户名<input id="adminUsername" value="' + esc(u.username || '') + '" placeholder="输入新用户名"></label>' +
      '<button class="btn" id="forceUsernameBtn">强制修改用户名</button>' +
      '<label>封禁范围<select id="banScope"><option value="none"' + ((u.ban_scope || 'none') === 'none' ? ' selected' : '') + '>不封禁</option><option value="gui"' + (u.ban_scope === 'gui' ? ' selected' : '') + '>只封禁 GUI</option><option value="all"' + (u.ban_scope === 'all' ? ' selected' : '') + '>GUI + CLI 全部封禁</option></select></label>' +
      '<label>解封时间（留空为永久）<input type="datetime-local" id="banUntil" value="' + toLocalInput(u.ban_until) + '"></label>' +
      '<label>封禁原因<textarea id="banReason" placeholder="会显示在客户端封禁页面">' + esc(u.ban_reason || '') + '</textarea></label>' +
      '<div class="admin-row"><button class="btn primary" id="saveBanBtn">保存封禁</button><button class="btn" id="unbanBtn">立即解封</button></div>' +
      '<span id="adminStatus" class="muted" style="font-size:10px"></span>' +
      '</div></div>' +
      '<div class="drawer-section"><h3>最近事件</h3>' + events + '</div>' +
      '<div class="drawer-section"><h3>该用户反馈</h3>' + feedback + '</div>';
    $('#userDrawer').classList.add('open');
    $('#drawerMask').classList.add('open');
    $('#forceUsernameBtn').addEventListener('click', async () => {
      try {
        await api('/admin/api/user/username', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({user_id:id, username:$('#adminUsername').value.trim()})});
        toast('用户名已强制修改');
        openUser(id);
      } catch (e) { $('#adminStatus').textContent = '修改失败：用户名可能重复或格式不正确'; }
    });
    $('#saveBanBtn').addEventListener('click', async () => {
      const scope = $('#banScope').value;
      const untilValue = $('#banUntil').value;
      const until = untilValue ? Math.floor(new Date(untilValue).getTime() / 1000) : 0;
      const reason = $('#banReason').value.trim();
      if (scope !== 'none' && !reason) { $('#adminStatus').textContent = '请填写封禁原因'; return; }
      if (scope !== 'none' && untilValue && until <= Math.floor(Date.now() / 1000)) {
        $('#adminStatus').textContent = '解封时间必须晚于当前时间；留空表示永久封禁';
        return;
      }
      try {
        await api('/admin/api/ban', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({user_id:id, scope:scope, until:until, reason:reason})});
        toast(scope === 'none' ? '已解除封禁' : '封禁已保存');
        openUser(id); loadUsers();
      } catch (e) { $('#adminStatus').textContent = '保存封禁失败'; }
    });
    $('#unbanBtn').addEventListener('click', async () => {
      try {
        await api('/admin/api/ban', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({user_id:id, scope:'none', until:0, reason:''})});
        toast('已解封');
        openUser(id); loadUsers();
      } catch (e) { $('#adminStatus').textContent = '解封失败'; }
    });
  } catch (e) { toast('加载用户详情失败'); }
}
function closeDrawer() { $('#userDrawer').classList.remove('open'); $('#drawerMask').classList.remove('open'); }
$('#drawerClose').addEventListener('click', closeDrawer);
$('#drawerMask').addEventListener('click', closeDrawer);
async function loadAnnouncement() {
  try {
    const d = await api('/admin/api/announcement');
    const a = d.announcement;
    $('#annEnabled').checked = a.enabled === '1';
    $('#annId').value = a.id || '';
    $('#annTitle').value = a.title || '';
    $('#annBody').value = a.body || '';
    $('#annLink').value = a.link || '';
    $('#annLinkText').value = a.link_text || '';
    $('#annStatus').textContent = '已加载';
  } catch (e) { toast('加载公告失败'); }
}
$('#annSave').addEventListener('click', async () => {
  const payload = {
    enabled: $('#annEnabled').checked ? '1' : '0',
    id: $('#annId').value.trim(),
    title: $('#annTitle').value.trim(),
    body: $('#annBody').value,
    link: $('#annLink').value.trim(),
    link_text: $('#annLinkText').value.trim()
  };
  if (!payload.title || !payload.body) { toast('标题和正文不能为空'); return; }
  try {
    $('#annSave').disabled = true;
    const d = await api('/admin/api/announcement', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
    $('#annId').value = d.announcement.id;
    $('#annStatus').textContent = '已保存 · ' + new Date().toLocaleTimeString('zh-CN');
    toast('公告已保存');
  } catch (e) { toast('保存公告失败'); }
  finally { $('#annSave').disabled = false; }
});
$('#chartDays').addEventListener('change', async () => {
  try { drawChart(await api('/admin/api/activity?days=' + $('#chartDays').value)); } catch (e) { toast('加载趋势失败'); }
});
let requestStatus = 'pending';
async function loadRequests() {
  try {
    const d = await api('/admin/api/id-requests?status=' + encodeURIComponent(requestStatus));
    const rows = d.rows || [];
    const pending = rows.filter((r) => r.status === 'pending').length;
    const badge = $('#reqBadge');
    badge.textContent = pending || '';
    badge.style.display = pending ? 'inline-flex' : 'none';
    $('#requestsTable').innerHTML = rows.length ? '<table><thead><tr><th>时间</th><th>用户名</th><th>当前随机 ID</th><th>状态</th><th>操作</th></tr></thead><tbody>' +
      rows.map((r) => '<tr><td class="muted">' + fmt(r.requested_at) + '</td><td>' + esc(r.username || '—') + '</td><td class="mono">' + esc(r.user_id.slice(0, 12)) + '</td><td><span class="pill ' + (r.status === 'pending' ? 'gold' : r.status === 'approved' ? 'on' : '') + '">' + esc(r.status) + '</span></td><td>' +
      (r.status === 'pending' ? '<button class="btn" data-approve="' + r.id + '">同意换号</button> <button class="btn danger" data-reject="' + r.id + '">拒绝</button>' : (r.reviewed_at ? fmt(r.reviewed_at) : '—')) + '</td></tr>').join('') + '</tbody></table>' :
      '<div class="empty">没有申请记录</div>';
    document.querySelectorAll('[data-approve]').forEach((b) => b.addEventListener('click', () => reviewRequest(Number(b.dataset.approve), true)));
    document.querySelectorAll('[data-reject]').forEach((b) => b.addEventListener('click', () => reviewRequest(Number(b.dataset.reject), false)));
    document.querySelectorAll('[data-req-status]').forEach((b) => b.classList.toggle('active', b.dataset.reqStatus === requestStatus));
  } catch (e) { toast('加载申请失败'); }
}
async function reviewRequest(id, approve) {
  if (!confirm(approve ? '同意后会立即生成新的随机 ID，确定？' : '确定拒绝该申请？')) return;
  try {
    await api('/admin/api/id-requests/review', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:id, approve:approve})});
    toast(approve ? '已同意并生成新 ID' : '已拒绝');
    loadRequests();
  } catch (e) { toast('操作失败'); }
}
document.querySelectorAll('[data-req-status]').forEach((b) => b.addEventListener('click', () => { requestStatus = b.dataset.reqStatus; loadRequests(); }));
$('#reqRefresh').addEventListener('click', loadRequests);
let appealStatus = 'pending';
async function loadAppeals() {
  try {
    const d = await api('/admin/api/appeals?status=' + encodeURIComponent(appealStatus));
    const rows = d.rows || [];
    const pending = rows.filter((r) => r.status === 'pending').length;
    const badge = $('#appealBadge');
    badge.textContent = pending || '';
    badge.style.display = pending ? 'inline-flex' : 'none';
    $('#appealsTable').innerHTML = rows.length ? '<table><thead><tr><th>时间</th><th>用户名</th><th>申诉理由</th><th>封禁范围</th><th>状态</th><th>操作</th></tr></thead><tbody>' +
      rows.map((r) => '<tr><td class="muted">' + fmt(r.created_at) + '</td><td>' + esc(r.username || '—') + '<br><span class="mono muted">' + esc(r.user_id.slice(0, 10)) + '</span></td><td style="max-width:320px;white-space:pre-wrap">' + esc(r.reason) + '</td><td>' + esc(r.ban_scope === 'all' ? 'GUI + CLI' : r.ban_scope === 'gui' ? 'GUI' : '—') + '<br><span class="muted">' + esc(r.ban_reason || '') + '</span></td><td><span class="pill ' + (r.status === 'pending' ? 'gold' : r.status === 'approved' ? 'on' : '') + '">' + esc(r.status) + '</span></td><td>' +
      (r.status === 'pending' ? '<button class="btn" data-appeal-approve="' + r.id + '">同意解封</button> <button class="btn danger" data-appeal-reject="' + r.id + '">拒绝</button>' : (r.reviewed_at ? fmt(r.reviewed_at) : '—')) + '</td></tr>').join('') + '</tbody></table>' :
      '<div class="empty">没有申诉记录</div>';
    document.querySelectorAll('[data-appeal-approve]').forEach((b) => b.addEventListener('click', () => reviewAppeal(Number(b.dataset.appealApprove), true)));
    document.querySelectorAll('[data-appeal-reject]').forEach((b) => b.addEventListener('click', () => reviewAppeal(Number(b.dataset.appealReject), false)));
    document.querySelectorAll('[data-appeal-status]').forEach((b) => b.classList.toggle('active', b.dataset.appealStatus === appealStatus));
  } catch (e) { toast('加载申诉失败'); }
}
async function reviewAppeal(id, approve) {
  if (!confirm(approve ? '同意后立即解除该账号封禁，确定？' : '确定拒绝该申诉？')) return;
  try {
    await api('/admin/api/appeals/review', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:id, approve:approve})});
    toast(approve ? '已同意并解封' : '已拒绝');
    loadAppeals();
  } catch (e) { toast('操作失败'); }
}
document.querySelectorAll('[data-appeal-status]').forEach((b) => b.addEventListener('click', () => { appealStatus = b.dataset.appealStatus; loadAppeals(); }));
$('#appealRefresh').addEventListener('click', loadAppeals);
async function loadPolicy() {
  try {
    const d = await api('/admin/api/policy');
    const p = d.policy;
    $('#polEnabled').checked = p.enabled === '1';
    $('#polForce').checked = p.force === '1';
    $('#polTarget').value = p.target_version || '';
    $('#polMin').value = p.min_version || '';
    $('#polMessage').value = p.message || '';
    $('#polGuiUrl').value = p.gui_url || '';
    $('#polGuiSha').value = p.gui_sha256 || '';
    $('#polCliUrl').value = p.cli_url || '';
    $('#polCliSha').value = p.cli_sha256 || '';
    $('#polStatus').textContent = p.force === '1' ? '当前：强制更新已开启' : '当前：未强制';
  } catch (e) { toast('加载版本策略失败'); }
}
$('#polSave').addEventListener('click', async () => {
  const payload = {
    enabled: $('#polEnabled').checked ? '1' : '0',
    force: $('#polForce').checked ? '1' : '0',
    target_version: $('#polTarget').value.trim(),
    min_version: $('#polMin').value.trim(),
    message: $('#polMessage').value,
    gui_url: $('#polGuiUrl').value.trim(),
    gui_sha256: $('#polGuiSha').value.trim(),
    cli_url: $('#polCliUrl').value.trim(),
    cli_sha256: $('#polCliSha').value.trim()
  };
  if (payload.force === '1' && (!payload.target_version || !payload.gui_url || !payload.gui_sha256 || !payload.cli_url || !payload.cli_sha256)) {
    toast('强制模式需要目标版本、GUI/CLI 地址和 SHA-256'); return;
  }
  try {
    $('#polSave').disabled = true;
    await api('/admin/api/policy', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
    $('#polStatus').textContent = '已保存 · ' + new Date().toLocaleTimeString('zh-CN');
    toast(payload.force === '1' ? '强制更新已开启' : '版本策略已保存');
  } catch (e) { toast('保存版本策略失败'); }
  finally { $('#polSave').disabled = false; }
});
$('#themeSelect').addEventListener('change', (e) => applyTheme(e.target.value));
applyTheme(savedTheme);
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
        if path in ('/admin/export/users.csv', '/admin/export/feedback.csv'):
            return self.export_csv(path)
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
        if parsed.path == '/api/identity':
            return self.handle_identity(False)
        if parsed.path == '/api/identity/request':
            return self.handle_identity(True)
        if parsed.path == '/api/identity/appeal':
            return self.handle_appeal()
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
        if path == '/admin/api/user':
            return self.api_user_detail(query)
        if path == '/admin/api/announcement':
            return json_response(self, 200, {'ok': True, 'announcement': read_announcement()})
        if path == '/admin/api/policy':
            return json_response(self, 200, {'ok': True, 'policy': read_policy()})
        if path == '/admin/api/appeals':
            status = (query.get('status') or [''])[0]
            connection = db_connect()
            rows = identity_store.list_appeals(connection, status)
            connection.close()
            return json_response(self, 200, {'ok': True, 'rows': rows})
        if path == '/admin/api/id-requests':
            status = (query.get('status') or [''])[0]
            connection = db_connect()
            rows = identity_store.list_requests(connection, status)
            connection.close()
            return json_response(self, 200, {'ok': True, 'rows': rows})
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
        feedback_read = connection.execute("SELECT COUNT(*) FROM feedback WHERE status='read'").fetchone()[0]
        feedback_archived = connection.execute("SELECT COUNT(*) FROM feedback WHERE status='archived'").fetchone()[0]
        pending_requests = connection.execute("SELECT COUNT(*) FROM id_requests WHERE status='pending'").fetchone()[0]
        pending_appeals = connection.execute("SELECT COUNT(*) FROM ban_appeals WHERE status='pending'").fetchone()[0]
        gui_users = connection.execute("SELECT COUNT(*) FROM users WHERE platform LIKE 'gui/%'").fetchone()[0]
        cli_users = connection.execute("SELECT COUNT(*) FROM users WHERE platform LIKE 'cli/%'").fetchone()[0]
        today_start = stamp // 86400 * 86400
        today_launches = connection.execute("SELECT COUNT(*) FROM events WHERE event='launch' AND ts >= ?", (today_start,)).fetchone()[0]
        today_preprocess = connection.execute("SELECT COUNT(*) FROM events WHERE event='preprocess' AND ts >= ?", (today_start,)).fetchone()[0]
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
            'feedback_read': feedback_read, 'feedback_archived': feedback_archived,
            'pending_requests': pending_requests, 'pending_appeals': pending_appeals,
            'gui_users': gui_users, 'cli_users': cli_users,
            'today_launches': today_launches, 'today_preprocess': today_preprocess,
            'db_size': os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0,
            'uptime': stamp - START_TIME,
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
        flags = identity_store.user_flags(
            connection, [row['id'] for row in rows])
        connection.close()
        cutoff = now() - ONLINE_SECONDS
        result_rows = []
        for row in rows:
            item = dict(row)
            item['username'] = flags.get(row['id'], {}).get('username', '')
            item['ban_scope'] = flags.get(row['id'], {}).get('ban_scope', 'none')
            item['ban_reason'] = flags.get(row['id'], {}).get('ban_reason', '')
            item['ban_until'] = flags.get(row['id'], {}).get('ban_until', 0)
            result_rows.append(item)
        return json_response(self, 200, {'ok': True, 'total': total, 'page': page,
                                        'limit': limit, 'rows': result_rows,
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

    def api_user_detail(self, query):
        ident = (query.get('id') or [''])[0][:64]
        if not ident:
            return json_response(self, 400, {'ok': False, 'error': 'missing id'})
        connection = db_connect()
        user = connection.execute('SELECT * FROM users WHERE id=?', (ident,)).fetchone()
        if not user:
            connection.close()
            return json_response(self, 404, {'ok': False, 'error': 'not found'})
        events = connection.execute(
            'SELECT event, ts FROM events WHERE user_id=? ORDER BY ts DESC LIMIT 80',
            (ident,)).fetchall()
        feedback = connection.execute(
            'SELECT id, message, created_at, version, platform, status FROM feedback WHERE user_id=? ORDER BY created_at DESC LIMIT 30',
            (ident,)).fetchall()
        identity = connection.execute(
            'SELECT username, ban_scope, ban_reason, ban_until FROM identities WHERE user_id=?',
            (ident,)).fetchone()
        connection.close()
        user_data = dict(user)
        user_data['username'] = identity['username'] if identity else ''
        user_data['ban_scope'] = identity['ban_scope'] if identity else 'none'
        user_data['ban_reason'] = identity['ban_reason'] if identity else ''
        user_data['ban_until'] = identity['ban_until'] if identity else 0
        return json_response(self, 200, {'ok': True, 'user': user_data,
                                        'events': [dict(row) for row in events],
                                        'feedback': [dict(row) for row in feedback]})

    def export_csv(self, path):
        if not current_session(self):
            return send(self, 401, 'unauthorized', 'text/plain; charset=utf-8')
        connection = db_connect()
        output = io.StringIO()
        writer = csv.writer(output)
        if path.endswith('users.csv'):
            writer.writerow(['anonymous_id', 'username', 'first_seen', 'last_seen', 'launches',
                             'preprocesses', 'last_version', 'platform'])
            for row in connection.execute(
                    'SELECT u.id, u.first_seen, u.last_seen, u.launches, u.preprocesses, u.last_version, u.platform, i.username FROM users u LEFT JOIN identities i ON i.user_id=u.id ORDER BY u.last_seen DESC'):
                writer.writerow([row['id'], row['username'] or '', time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(row['first_seen'])),
                                 time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(row['last_seen'])),
                                 row['launches'], row['preprocesses'], row['last_version'] or '', row['platform'] or ''])
            filename = 'cruciblecpp-users.csv'
        else:
            writer.writerow(['id', 'created_at', 'anonymous_id', 'status', 'version', 'platform', 'message'])
            for row in connection.execute(
                    'SELECT id, created_at, user_id, status, version, platform, message FROM feedback ORDER BY created_at DESC'):
                writer.writerow([row['id'], time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(row['created_at'])),
                                 row['user_id'], row['status'], row['version'] or '', row['platform'] or '', row['message']])
            filename = 'cruciblecpp-feedback.csv'
        connection.close()
        data = output.getvalue().encode('utf-8-sig')
        return send(self, 200, data, 'text/csv; charset=utf-8',
                    [('Content-Disposition', 'attachment; filename="' + filename + '"')])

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
        except Exception:
            return json_response(self, 400, {'ok': False, 'error': 'invalid json'})
        if parsed.path == '/admin/api/user/username':
            connection = db_connect()
            try:
                result = identity_store.force_username(
                    connection, str(payload.get('user_id', '')),
                    str(payload.get('username', '')))
            except ValueError as error:
                connection.close()
                return json_response(self, 400, {'ok': False, 'error': str(error)})
            connection.close()
            return json_response(self, 200, {'ok': True, 'identity': result})
        if parsed.path == '/admin/api/ban':
            try:
                until = int(payload.get('until', 0) or 0)
            except Exception:
                return json_response(self, 400, {'ok': False, 'error': 'invalid until'})
            connection = db_connect()
            try:
                result = identity_store.set_ban(
                    connection, str(payload.get('user_id', '')),
                    str(payload.get('scope', 'none')),
                    until, str(payload.get('reason', '')))
            except ValueError as error:
                connection.close()
                return json_response(self, 400, {'ok': False, 'error': str(error)})
            connection.close()
            return json_response(self, 200, {'ok': True, 'identity': result})
        if parsed.path == '/admin/api/appeals/review':
            try:
                appeal_id = int(payload.get('id', 0))
            except Exception:
                return json_response(self, 400, {'ok': False, 'error': 'invalid id'})
            connection = db_connect()
            try:
                result = identity_store.review_appeal(
                    connection, appeal_id, bool(payload.get('approve', False)),
                    str(payload.get('note', '')))
            except ValueError as error:
                connection.close()
                return json_response(self, 400, {'ok': False, 'error': str(error)})
            connection.close()
            return json_response(self, 200, {'ok': True, 'result': result})
        if parsed.path == '/admin/api/id-requests/review':
            try:
                request_id = int(payload.get('id', 0))
            except Exception:
                return json_response(self, 400, {'ok': False, 'error': 'invalid id'})
            connection = db_connect()
            try:
                result = identity_store.review(
                    connection, request_id,
                    bool(payload.get('approve', False)),
                    str(payload.get('note', '')))
            except ValueError as error:
                connection.close()
                return json_response(self, 400, {'ok': False, 'error': str(error)})
            connection.close()
            return json_response(self, 200, {'ok': True, 'result': result})
        if parsed.path == '/admin/api/announcement':
            data = {
                'enabled': '1' if str(payload.get('enabled', '1')) in ('1', 'true', 'yes', 'on') else '0',
                'id': str(payload.get('id', '')).strip()[:64] or str(now()),
                'title': str(payload.get('title', '')).strip()[:200],
                'body': str(payload.get('body', ''))[:8000],
                'link': str(payload.get('link', '')).strip()[:500],
                'link_text': str(payload.get('link_text', '')).strip()[:80],
            }
            if not data['title'] or not data['body']:
                return json_response(self, 400, {'ok': False, 'error': 'title and body required'})
            try:
                write_announcement(data)
            except RuntimeError as error:
                return json_response(self, 500, {'ok': False, 'error': str(error)})
            return json_response(self, 200, {'ok': True, 'announcement': data})
        if parsed.path == '/admin/api/policy':
            data = {
                'enabled': '1' if str(payload.get('enabled', '1')) in ('1', 'true', 'yes', 'on') else '0',
                'force': '1' if str(payload.get('force', '0')) in ('1', 'true', 'yes', 'on') else '0',
                'target_version': str(payload.get('target_version', '')).strip()[:32],
                'min_version': str(payload.get('min_version', '')).strip()[:32],
                'message': str(payload.get('message', ''))[:2000],
                'gui_url': str(payload.get('gui_url', '')).strip()[:1000],
                'gui_sha256': str(payload.get('gui_sha256', '')).strip()[:64],
                'cli_url': str(payload.get('cli_url', '')).strip()[:1000],
                'cli_sha256': str(payload.get('cli_sha256', '')).strip()[:64],
            }
            if data['force'] == '1' and (not data['target_version'] or not data['gui_url'] or not data['gui_sha256'] or not data['cli_url'] or not data['cli_sha256']):
                return json_response(self, 400, {'ok': False, 'error': 'force requires target, GUI and CLI URL/hash'})
            try:
                write_policy(data)
            except RuntimeError as error:
                return json_response(self, 500, {'ok': False, 'error': str(error)})
            return json_response(self, 200, {'ok': True, 'policy': data})
        try:
            feedback_id = int(payload.get('id', 0))
        except Exception:
            return json_response(self, 400, {'ok': False, 'error': 'invalid id'})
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

    def handle_identity(self, request_change):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return json_response(self, 400, {'ok': False, 'error': 'invalid body'})
        try:
            payload = json.loads(self.rfile.read(length).decode('utf-8', 'replace'))
        except Exception:
            return json_response(self, 400, {'ok': False, 'error': 'invalid json'})
        device = str(payload.get('device', '')).strip()[:64]
        try:
            connection = db_connect()
            if request_change:
                result = identity_store.request_change(connection, device)
            else:
                result = identity_store.sync(
                    connection, device, str(payload.get('id', '')).strip()[:64],
                    payload.get('username') if 'username' in payload else None)
            connection.close()
            return json_response(self, 200, {'ok': True, 'identity': result})
        except ValueError as error:
            return json_response(self, 400, {'ok': False, 'error': str(error)})
        except Exception:
            return json_response(self, 500, {'ok': False, 'error': 'identity service unavailable'})

    def handle_appeal(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return json_response(self, 400, {'ok': False, 'error': 'invalid body'})
        try:
            payload = json.loads(self.rfile.read(length).decode('utf-8', 'replace'))
            connection = db_connect()
            result = identity_store.submit_appeal(
                connection, str(payload.get('device', '')).strip()[:64],
                str(payload.get('reason', '')))
            connection.close()
            return json_response(self, 200, {'ok': True, 'identity': result})
        except ValueError as error:
            return json_response(self, 400, {'ok': False, 'error': str(error)})
        except Exception:
            return json_response(self, 500, {'ok': False, 'error': 'appeal service unavailable'})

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
