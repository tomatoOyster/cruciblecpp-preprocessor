"""Device-bound identity, usernames and random-ID change requests.

Python 3.5 compatible. This module only uses the existing SQLite database and
never exposes the device fingerprint to the admin frontend.
"""
import binascii
import calendar
import os
import re
import time

DEVICE_RE = re.compile(r'^[0-9a-f]{32,64}$')
ID_RE = re.compile(r'^[0-9a-f]{32}$')
USERNAME_RE = re.compile(r'^[\w\u4e00-\u9fff-]{2,24}$', re.UNICODE)


def init(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS identities (
        device_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL UNIQUE,
        username TEXT,
        username_key TEXT UNIQUE,
        username_changed_at INTEGER,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )''')
    connection.execute('''CREATE TABLE IF NOT EXISTS id_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        device_hash TEXT NOT NULL,
        user_id TEXT NOT NULL,
        requested_at INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        reviewed_at INTEGER,
        note TEXT
    )''')
    try:
        connection.execute('ALTER TABLE identities ADD COLUMN username_changed_at INTEGER')
    except Exception:
        pass
    connection.execute('CREATE INDEX IF NOT EXISTS idx_id_requests_device ON id_requests(device_hash, requested_at)')
    connection.execute('CREATE INDEX IF NOT EXISTS idx_id_requests_status ON id_requests(status, requested_at)')
    connection.commit()


def _day_start(stamp):
    # Daily limits follow China Standard Time (UTC+8), not the server clock.
    local = time.gmtime(stamp + 8 * 3600)
    return int(calendar.timegm((local.tm_year, local.tm_mon, local.tm_mday,
                                0, 0, 0, 0, 0, 0))) - 8 * 3600


def _new_id(connection):
    for _ in range(20):
        value = binascii.hexlify(os.urandom(16)).decode('ascii')
        if not connection.execute('SELECT 1 FROM identities WHERE user_id=?', (value,)).fetchone() \
                and not connection.execute('SELECT 1 FROM users WHERE id=?', (value,)).fetchone():
            return value
    raise RuntimeError('unable to allocate id')


def _valid_device(value):
    return bool(value and DEVICE_RE.match(value))


def _valid_id(value):
    return bool(value and ID_RE.match(value))


def _validate_username(value):
    value = (value or '').strip()
    if not value:
        return ''
    if not USERNAME_RE.match(value):
        raise ValueError('用户名需为 2-24 位字母、数字、中文、下划线或短横线')
    return value


def _identity_row(connection, device):
    return connection.execute('SELECT * FROM identities WHERE device_hash=?', (device,)).fetchone()


def _request_state(connection, device):
    return connection.execute(
        'SELECT id, status, requested_at, reviewed_at FROM id_requests '
        'WHERE device_hash=? ORDER BY id DESC LIMIT 1', (device,)).fetchone()


def _response(connection, row):
    request = _request_state(connection, row['device_hash'])
    return {
        'id': row['user_id'],
        'username': row['username'] or '',
        'request': None if not request else {
            'id': request['id'],
            'status': request['status'],
            'requested_at': request['requested_at'],
            'reviewed_at': request['reviewed_at'],
        },
    }


def sync(connection, device, candidate_id, username):
    if not _valid_device(device):
        raise ValueError('invalid device')
    row = _identity_row(connection, device)
    stamp = int(time.time())
    if row is None:
        official = candidate_id if _valid_id(candidate_id) else _new_id(connection)
        if connection.execute('SELECT 1 FROM identities WHERE user_id=?', (official,)).fetchone():
            official = _new_id(connection)
        connection.execute(
            'INSERT INTO identities (device_hash, user_id, username, username_key, username_changed_at, created_at, updated_at) '
            'VALUES (?, ?, NULL, NULL, NULL, ?, ?)', (device, official, stamp, stamp))
        row = _identity_row(connection, device)
    if username is not None:
        set_username(connection, device, username)
        row = _identity_row(connection, device)
    # Keep the users table in sync even if telemetry has not arrived yet.
    if not connection.execute('SELECT 1 FROM users WHERE id=?', (row['user_id'],)).fetchone():
        connection.execute(
            'INSERT INTO users (id, first_seen, last_seen, launches, preprocesses) VALUES (?, ?, ?, 0, 0)',
            (row['user_id'], stamp, stamp))
    connection.commit()
    return _response(connection, row)


def set_username(connection, device, username):
    row = _identity_row(connection, device)
    if row is None:
        raise ValueError('identity not initialized')
    value = _validate_username(username)
    key = value.lower() if value else None
    if key:
        other = connection.execute(
            'SELECT device_hash FROM identities WHERE username_key=? AND device_hash<>?',
            (key, device)).fetchone()
        if other:
            raise ValueError('用户名已被使用')
    current = row['username'] or ''
    now = int(time.time())
    changed_at = row['username_changed_at']
    if value != current:
        if changed_at and changed_at >= _day_start(now):
            raise ValueError('用户名今天已经修改过，请明天再试')
        changed_at = now
    connection.execute(
        'UPDATE identities SET username=?, username_key=?, username_changed_at=?, updated_at=? WHERE device_hash=?',
        (value or None, key, changed_at, now, device))
    connection.commit()
    return _response(connection, _identity_row(connection, device))


def request_change(connection, device):
    if not _valid_device(device):
        raise ValueError('invalid device')
    row = _identity_row(connection, device)
    if row is None:
        raise ValueError('identity not initialized')
    pending = connection.execute(
        "SELECT 1 FROM id_requests WHERE device_hash=? AND status='pending'", (device,)).fetchone()
    if pending:
        raise ValueError('已有一个待审批申请')
    now = int(time.time())
    recent = connection.execute(
        'SELECT 1 FROM id_requests WHERE device_hash=? AND requested_at>=?',
        (device, _day_start(now))).fetchone()
    if recent:
        raise ValueError('今天已经申请过，请明天再试')
    connection.execute(
        'INSERT INTO id_requests (device_hash, user_id, requested_at, status) VALUES (?, ?, ?, ?)',
        (device, row['user_id'], now, 'pending'))
    connection.commit()
    return _response(connection, _identity_row(connection, device))


def list_requests(connection, status):
    where = ''
    params = []
    if status in ('pending', 'approved', 'rejected'):
        where = 'WHERE r.status=?'
        params = [status]
    rows = connection.execute(
        'SELECT r.id, r.device_hash, r.user_id, r.requested_at, r.status, r.reviewed_at, r.note, '
        'i.username FROM id_requests r LEFT JOIN identities i ON i.device_hash=r.device_hash '
        + where + ' ORDER BY CASE r.status WHEN \'pending\' THEN 0 ELSE 1 END, r.id DESC LIMIT 300',
        params).fetchall()
    return [{
        'id': row['id'],
        'user_id': row['user_id'],
        'username': row['username'] or '',
        'requested_at': row['requested_at'],
        'status': row['status'],
        'reviewed_at': row['reviewed_at'],
        'note': row['note'] or '',
    } for row in rows]


def review(connection, request_id, approve, note=''):
    request = connection.execute(
        'SELECT * FROM id_requests WHERE id=? AND status=\'pending\'', (request_id,)).fetchone()
    if request is None:
        raise ValueError('申请不存在或已处理')
    now = int(time.time())
    new_id = request['user_id']
    if approve:
        new_id = _new_id(connection)
        old_id = request['user_id']
        user = connection.execute('SELECT * FROM users WHERE id=?', (old_id,)).fetchone()
        if user:
            connection.execute(
                'INSERT OR REPLACE INTO users (id, first_seen, last_seen, launches, preprocesses, last_version, platform) '
                'VALUES (?, ?, ?, ?, ?, ?, ?)',
                (new_id, user['first_seen'], user['last_seen'], user['launches'],
                 user['preprocesses'], user['last_version'], user['platform']))
            connection.execute('UPDATE events SET user_id=? WHERE user_id=?', (new_id, old_id))
            connection.execute('UPDATE feedback SET user_id=? WHERE user_id=?', (new_id, old_id))
            connection.execute('DELETE FROM users WHERE id=?', (old_id,))
        else:
            connection.execute(
                'INSERT OR IGNORE INTO users (id, first_seen, last_seen, launches, preprocesses) VALUES (?, ?, ?, 0, 0)',
                (new_id, now, now))
        connection.execute('UPDATE identities SET user_id=?, updated_at=? WHERE device_hash=?',
                           (new_id, now, request['device_hash']))
    connection.execute(
        'UPDATE id_requests SET status=?, reviewed_at=?, note=?, user_id=? WHERE id=?',
        ('approved' if approve else 'rejected', now, (note or '')[:500],
         new_id if approve else request['user_id'], request_id))
    connection.commit()
    return {'approved': bool(approve), 'new_id': new_id if approve else request['user_id']}


def username_map(connection, user_ids):
    if not user_ids:
        return {}
    placeholders = ','.join(['?'] * len(user_ids))
    rows = connection.execute(
        'SELECT user_id, username FROM identities WHERE user_id IN (' + placeholders + ')',
        list(user_ids)).fetchall()
    return {row['user_id']: row['username'] or '' for row in rows}
