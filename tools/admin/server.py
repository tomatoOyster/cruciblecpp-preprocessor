#!/usr/bin/env python3
# CrucibleCpp admin/telemetry service.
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
        platform TEXT
    )''')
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


def redirect(handler, location, headers=None):
    handler.send_response(302)
    handler.send_header('Location', location)
    handler.send_header('Content-Length', '0')
    if headers:
        for name, value in headers:
            handler.send_header(name, value)
    handler.end_headers()


LOGIN_PAGE = '''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CrucibleCpp 管理后台</title>
<style>
:root{--bg:#071b1a;--panel:#0d2b28;--line:#1d4a44;--text:#e6f7f3;--muted:#8ebbb2;--accent:#27d4b5;--danger:#ff7b72}
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:radial-gradient(circle at 50% 0,#0e3d36 0,#061514 60%);color:var(--text);font:15px/1.5 "Segoe UI",system-ui,sans-serif}
.card{width:min(420px,calc(100% - 36px));background:rgba(13,43,40,.92);border:1px solid var(--line);border-radius:18px;padding:34px 32px;box-shadow:0 24px 80px rgba(0,0,0,.45)}
.brand{font-weight:700;font-size:20px;letter-spacing:.5px;margin-bottom:6px}.sub{color:var(--muted);font-size:13px;margin-bottom:26px}
label{display:block;font-size:13px;color:var(--muted);margin-bottom:8px}input{width:100%;padding:13px 14px;border-radius:10px;border:1px solid var(--line);background:#071f1c;color:var(--text);font-size:16px;outline:none}input:focus{border-color:var(--accent);box-shadow:0 0 0 3px rgba(39,212,181,.14)}
button{margin-top:18px;width:100%;padding:13px;border:0;border-radius:10px;background:var(--accent);color:#04221d;font-weight:700;font-size:15px;cursor:pointer}button:hover{filter:brightness(1.08)}.err{color:var(--danger);font-size:13px;margin-top:12px}
</style></head><body><div class="card"><div class="brand">CrucibleCpp</div><div class="sub">管理后台 · 需要密码</div>
<form method="post" action="/admin/login"><label for="password">访问密码</label><input id="password" name="password" type="password" autocomplete="current-password" autofocus><button type="submit">进入后台</button></form>
{{ERROR}}</div></body></html>'''


DASHBOARD_PAGE = '''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="15">
<title>CrucibleCpp 管理后台</title>
<style>
:root{--bg:#071b1a;--panel:#0d2b28;--panel2:#0a211e;--line:#1d4a44;--text:#e6f7f3;--muted:#8ebbb2;--accent:#27d4b5;--danger:#ff7b72;--gold:#f2c14e}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 50% -20%,#0e3d36 0,#061514 55%);color:var(--text);font:14px/1.5 "Segoe UI",system-ui,sans-serif;min-height:100vh}
.wrap{max-width:1180px;margin:0 auto;padding:32px 22px 60px}.top{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:24px}.brand{font-weight:700;font-size:22px;letter-spacing:.4px}.brand small{display:block;color:var(--muted);font-size:12px;font-weight:400;margin-top:3px}
.logout{color:var(--muted);text-decoration:none;border:1px solid var(--line);border-radius:9px;padding:8px 12px;font-size:13px}.logout:hover{color:var(--text);border-color:var(--accent)}
.cards{display:grid;grid-template-columns:repeat(5,1fr);gap:14px;margin-bottom:22px}.card{background:rgba(13,43,40,.9);border:1px solid var(--line);border-radius:15px;padding:18px 18px 16px;min-height:112px;box-shadow:0 12px 36px rgba(0,0,0,.18)}
.card .k{color:var(--muted);font-size:12px;letter-spacing:.4px;text-transform:uppercase}.card .v{font-size:32px;font-weight:700;line-height:1.15;margin-top:10px;color:var(--text)}.card .v.accent{color:var(--accent)}.card .v.gold{color:var(--gold)}
.panel{background:rgba(13,43,40,.9);border:1px solid var(--line);border-radius:15px;overflow:hidden}.panel-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;padding:18px 20px;border-bottom:1px solid var(--line)}.panel-head h2{font-size:15px;margin:0}.panel-head span{color:var(--muted);font-size:12px}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:13px 20px;border-bottom:1px solid rgba(29,74,68,.6);font-size:13px;white-space:nowrap}th{color:var(--muted);font-weight:500;font-size:11px;letter-spacing:.5px;text-transform:uppercase;background:var(--panel2)}tr:hover td{background:rgba(39,212,181,.035)}td.id{font-family:Consolas,monospace;color:var(--accent)}td.num{font-variant-numeric:tabular-nums;font-weight:600}td.time{color:var(--muted)}.empty{padding:36px 20px;color:var(--muted);text-align:center}.note{margin-top:16px;color:var(--muted);font-size:12px}
.feedback-message{white-space:pre-wrap;word-break:break-word;min-width:280px;max-width:620px;font-size:13px;line-height:1.55}
@media(max-width:820px){.cards{grid-template-columns:repeat(2,1fr)}.wrap{padding:20px 14px 40px}table{display:block;overflow-x:auto}th,td{padding:11px 14px}}
</style></head><body><div class="wrap">
<div class="top"><div class="brand">CrucibleCpp 管理后台<small>实时用户数按最近 5 分钟活跃计算 · 每 15 秒刷新</small></div><a class="logout" href="/admin/logout">退出</a></div>
<div class="cards">
<div class="card"><div class="k">实时在线</div><div class="v accent">{{ONLINE}}</div></div>
<div class="card"><div class="k">累计用户</div><div class="v">{{USERS}}</div></div>
<div class="card"><div class="k">GUI/CLI 启动</div><div class="v gold">{{LAUNCHES}}</div></div>
<div class="card"><div class="k">预处理次数</div><div class="v">{{PREPROC}}</div></div>
<div class="card"><div class="k">意见反馈</div><div class="v gold">{{FEEDBACK_COUNT}}</div></div>
</div>
<div class="panel"><div class="panel-head"><h2>用户明细</h2><span>共 {{USERS}} 位用户</span></div>{{ROWS}}</div>
<div class="panel" style="margin-top:18px"><div class="panel-head"><h2>意见反馈</h2><span>共 {{FEEDBACK_COUNT}} 条</span></div>{{FEEDBACK_ROWS}}</div>
<div class="note">本页面只统计客户端主动上报的匿名安装 ID、启动次数和预处理次数；反馈区显示用户主动提交的内容。不包含源文件路径或文件内容。</div>
</div></body></html>'''


def render_login(error=''):
    message = '<div class="err">%s</div>' % html.escape(error) if error else ''
    return LOGIN_PAGE.replace('{{ERROR}}', message)


def render_dashboard():
    connection = db_connect()
    cutoff = now() - ONLINE_SECONDS
    online = connection.execute('SELECT COUNT(*) FROM users WHERE last_seen >= ?', (cutoff,)).fetchone()[0]
    users = connection.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    launches = connection.execute('SELECT COALESCE(SUM(launches),0) FROM users').fetchone()[0]
    preprocess = connection.execute('SELECT COALESCE(SUM(preprocesses),0) FROM users').fetchone()[0]
    rows = connection.execute('SELECT * FROM users ORDER BY last_seen DESC LIMIT 500').fetchall()
    feedback_rows = connection.execute('SELECT * FROM feedback ORDER BY created_at DESC LIMIT 500').fetchall()
    feedback_count = connection.execute('SELECT COUNT(*) FROM feedback').fetchone()[0]
    connection.close()
    if rows:
        pieces = ['<table><thead><tr><th>匿名 ID</th><th>首次出现</th><th>最后活跃</th><th>启动</th><th>预处理</th><th>版本</th><th>平台</th></tr></thead><tbody>']
        for row in rows:
            ident = html.escape(row['id'])
            shown = ident[:12] + ('…' if len(ident) > 12 else '')
            first = time.strftime('%Y-%m-%d %H:%M', time.localtime(row['first_seen']))
            last = time.strftime('%Y-%m-%d %H:%M', time.localtime(row['last_seen']))
            version = html.escape(row['last_version'] or '—')
            platform = html.escape(row['platform'] or '—')
            pieces.append('<tr><td class="id" title="%s">%s</td><td class="time">%s</td><td class="time">%s</td><td class="num">%d</td><td class="num">%d</td><td>%s</td><td>%s</td></tr>' % (ident, shown, first, last, row['launches'], row['preprocesses'], version, platform))
        pieces.append('</tbody></table>')
        table = ''.join(pieces)
    else:
        table = '<div class="empty">还没有客户端上报数据。</div>'
    if feedback_rows:
        feedback_pieces = ['<table><thead><tr><th>时间</th><th>匿名 ID</th><th>版本 / 平台</th><th>反馈内容</th></tr></thead><tbody>']
        for row in feedback_rows:
            ident = html.escape(row['user_id'])
            shown = ident[:12] + ('…' if len(ident) > 12 else '')
            created = time.strftime('%Y-%m-%d %H:%M', time.localtime(row['created_at']))
            version = html.escape(row['version'] or '—')
            platform = html.escape(row['platform'] or '—')
            message = html.escape(row['message']).replace('\n', '<br>')
            feedback_pieces.append('<tr><td class="time">%s</td><td class="id" title="%s">%s</td><td>%s / %s</td><td class="feedback-message">%s</td></tr>' % (created, ident, shown, version, platform, message))
        feedback_pieces.append('</tbody></table>')
        feedback_table = ''.join(feedback_pieces)
    else:
        feedback_table = '<div class="empty">还没有用户提交反馈。</div>'
    page = DASHBOARD_PAGE.replace('{{ONLINE}}', str(online)).replace('{{USERS}}', str(users))
    page = page.replace('{{LAUNCHES}}', str(launches)).replace('{{PREPROC}}', str(preprocess)).replace('{{ROWS}}', table)
    page = page.replace('{{FEEDBACK_COUNT}}', str(feedback_count)).replace('{{FEEDBACK_ROWS}}', feedback_table)
    return page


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
        if parsed.path == '/admin/login':
            return self.handle_login()
        if parsed.path == '/api/telemetry':
            return self.handle_telemetry()
        if parsed.path == '/api/feedback':
            return self.handle_feedback()
        return send(self, 404, 'not found', 'text/plain; charset=utf-8')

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
