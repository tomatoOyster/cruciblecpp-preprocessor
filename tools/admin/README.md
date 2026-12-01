# CrucibleCpp Admin

Server-side telemetry collector and admin dashboard for CrucibleCpp.

## Runtime

- Python 3.5+ standard library only
- SQLite 3
- Nginx reverse proxy
- systemd

The service binds `127.0.0.1:8787`; Nginx routes `/admin/` and `/api/telemetry` to it.

## Files

```text
server.py                    service and dashboard
cruciblecpp-admin.service    systemd unit
```

## Deploy outline

```bash
mkdir -p /opt/cruciblecpp-admin /etc/cruciblecpp-admin /var/lib/cruciblecpp-admin
install -m 755 server.py /opt/cruciblecpp-admin/server.py
install -m 640 config.json /etc/cruciblecpp-admin/config.json
install -m 644 cruciblecpp-admin.service /etc/systemd/system/
chown root:www-data /etc/cruciblecpp-admin/config.json
chown -R www-data:www-data /var/lib/cruciblecpp-admin
systemctl daemon-reload
systemctl enable --now cruciblecpp-admin
```

`config.json` contains a PBKDF2-SHA256 hash, salt, and iteration count; it is not stored in Git.

## Nginx

```nginx
location = /admin { return 301 /admin/; }
location ^~ /admin/ {
    proxy_pass http://127.0.0.1:8787;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
location = /api/telemetry {
    proxy_pass http://127.0.0.1:8787;
    proxy_http_version 1.1;
    client_max_body_size 16k;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

## Data

SQLite database: `/var/lib/cruciblecpp-admin/telemetry.db`

`users` stores anonymous ID, first/last seen, launches, successful preprocesses, last version and product/platform. No source, paths, or file contents are stored.

## Online definition

Online users are unique IDs with `last_seen` within the last 300 seconds. The dashboard refreshes every 15 seconds.
