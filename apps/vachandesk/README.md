# VachanDesk

Get a clear yes before doing extra work. A small Flask app: each extra gets a price, the client
says yes from a private link, and the running tally shows what has been agreed and not billed.

Python 3.11+, SQLite, one Linux server. No outside calls, no CDN, no build step.

## Run it locally

    python3 -m venv ~/venv-vachandesk && . ~/venv-vachandesk/bin/activate
    pip install -r requirements.txt
    flask --app app init
    gunicorn -c gunicorn.conf.py 'app:create_app()'

Open http://localhost:8000. `init` is safe to run at every start. It creates `DATA_DIR`
(mode 0700), `link.key`, the database, and applies migrations.

Tests:

    pip install -r requirements-dev.txt
    pytest --cov=app tests

## Settings

All are environment variables. A bad value stops start-up with a one-line reason.

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `./data` (`/data` in Docker) | Database, key, backups |
| `PUBLIC_URL` | `http://localhost:8000` | The exact address users open. Its path is the URL prefix; `https` turns on Secure cookies and HSTS; client links are built from it |
| `PROXY_HOPS` | `0` | Trusted reverse proxies, usually `1`. If left `0` behind a proxy, everyone shares one IP and one throttle |
| `BIND` | `127.0.0.1:8000` (`0.0.0.0:8000` in Docker) | gunicorn address |
| `WEB_WORKERS` / `WEB_THREADS` | `2` / `4` | gunicorn |
| `APP_TZ` | `Asia/Kolkata` | Service time zone: dates and expiry |
| `OPEN_SIGNUP` | `1` | `0` = a sign-up code is needed |
| `SIGNUP_CODES` | empty | `CODE:channel,CODE:channel`. Codes `[A-Z0-9-]{4,40}`, labels `[a-z0-9-]{1,30}`, `none` is reserved. Link: `/signup?code=CODE` |
| `PLANS_JSON` | `{"free":{"projects":50,"extras":1000}}` | Limits per plan; must contain `free` |
| `OPERATOR_NAME`, `OPERATOR_CONTACT` | empty | Shown on `/privacy`; `init` warns when empty |
| `BACKUP_DAYS` | `7` | Age at which backups are deleted |

## Deploy with systemd

    sudo useradd --system --home /var/lib/vachandesk vachandesk
    sudo install -d -o vachandesk -g vachandesk -m 700 /var/lib/vachandesk
    sudo cp -r app gunicorn.conf.py requirements.txt /opt/vachandesk/     # create the folder first
    sudo python3 -m venv /opt/vachandesk/venv
    sudo /opt/vachandesk/venv/bin/pip install -r /opt/vachandesk/requirements.txt
    sudo install -m 600 deploy/env.example /etc/vachandesk.env            # then edit it
    sudo cp deploy/vachandesk.service deploy/vachandesk-backup.* /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now vachandesk vachandesk-backup.timer

## Deploy with Docker

    docker build -t vachandesk .
    docker run -d --name vachandesk --restart unless-stopped -p 127.0.0.1:8000:8000 \
      -v vachandesk-data:/data -e PUBLIC_URL=https://desk.example.com -e PROXY_HOPS=1 \
      -e OPERATOR_NAME='...' -e OPERATOR_CONTACT='...' vachandesk
    # every 6 hours, from the host's cron:
    docker exec vachandesk flask --app app backup

The container runs as a non-root user with the volume on `/data` and checks `/healthz`.

## HTTPS

Put a reverse proxy in front for TLS: `deploy/nginx.conf` or `deploy/Caddyfile`. Set
`PUBLIC_URL` to the https address and `PROXY_HOPS=1`. To serve under a path, such as
`https://example.com/desk`, put the path in `PUBLIC_URL`; it works whether or not the proxy
strips the prefix. Keep the proxy's access log off: a client link is a secret.

## Backups

`flask --app app backup` writes `DATA_DIR/backups/<time>.db` while the app runs, and removes
backups older than `BACKUP_DAYS`. Run it every 6 hours: that interval is how many hours of
approvals a dead disk can lose.

- Copy the backups to another machine in India, **encrypted** (SQLite is not encrypted), for
  example with `age` or `gpg` before `rsync`. Apply the same age limit to the copies.
- **Keep a copy of `DATA_DIR/link.key` somewhere else**, not beside the backups. Without it,
  links already sent keep working but cannot be shown again. With it and a backup together,
  someone could say yes as a client.

## Restore

1. Stop the app.
2. Set the old `DATA_DIR` aside.
3. In a new, empty `DATA_DIR`, put the backup as `data.db` and the saved `link.key`.
4. Run `flask --app app init`.
5. **Repeat deletions:** delete again any workspace deleted since the backup. The request log
   has a `workspace_deleted` line with its number:
   `sqlite3 $DATA_DIR/data.db "PRAGMA foreign_keys=ON; PRAGMA recursive_triggers=ON; DELETE FROM workspaces WHERE id=N;"`
6. Start. Links sent after the backup answer "not found" and must be sent again.

## Operator commands

- `flask --app app reset-owner <login name>` prints a new recovery code and signs that owner
  out everywhere. **Check who is asking first**: whoever gets the code gets the workspace.
- `flask --app app report` prints counts by sign-up channel: workspaces, first extra sent,
  first approval, first marked billed, at least 28 days old, active in week 4. No names or
  amounts. Deleted workspaces are not counted.

## Running it safely

- Use an encrypted disk (LUKS or your provider's volume encryption) for `DATA_DIR`.
- The app logs one JSON line per request to stderr: time, IP address, workspace number, route
  pattern, status, duration. Keep these logs 180 days and no longer (for journald:
  `MaxRetentionSec=180day`). The privacy page says so.
- An approval cannot be edited in the app, and database triggers stop a bug from doing it.
  Someone with the database file can drop a trigger, so never call it tamper-proof.
- Do not run `INSERT OR REPLACE` or similar against the `workspaces` table by hand: replacing
  a workspace row deletes everything under it.

## Updating

Stop the app, run `flask --app app backup`, replace the code, install `requirements.txt`, run
`flask --app app init` (it copies the database before any migration), start. Migrations go
forward only; to go back, restore the copy. The app will not start if the database version and
the code differ.

## Renaming

The name is in `app/brand.py` only. Change it there, then rename the docs, the folder and the
files in `deploy/`. Cookies, the package and data files have neutral names. The stamp word
(PAKKA) is in `app/text/en.py`.
