# VachanDesk

Get a clear yes before doing extra work. A small Flask app: each extra gets a price, the client
says yes from a private link, and the running tally shows what has been agreed and not billed.

Python 3.11+, SQLite, one Linux server. No CDN, no build step, and no outside calls unless AI drafting
is turned on.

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
| `PLANS_JSON` | `{"free":{"projects":50,"extras":1000}}` | Limits per plan; must contain `free`. `extras` counts every version and noted item. Optional `clients` (200) and `versions` of one extra or scope (50) |
| `OPERATOR_NAME`, `OPERATOR_CONTACT` | empty | Shown on `/privacy`; `init` warns when empty |
| `BACKUP_DAYS` | `7` | Age at which backups are deleted |
| `AI_PROVIDER` | empty | Drafting from client messages: empty = none, `anthropic`, or `fake` for trying out. See below |
| `AI_MODEL`, `AI_API_KEY` | empty | Required with `anthropic`. The key comes from the environment only and is never printed |
| `AI_COMPANY`, `AI_COUNTRY`, `AI_RETENTION` | empty | Required with `anthropic`: who gets the text, where, and one plain sentence on how long they keep it. Shown to each owner before they turn it on |
| `AI_WORKSPACE_DAILY` | `10` | Messages one workspace may send in an Indian day |
| `AI_MONTHLY_BUDGET_INR`, `AI_MAX_COST_INR` | `500`, `5` | Messages a month for the whole service = the first divided by the second, rounded down |
| `AI_TIMEOUT_S` | `40` | One deadline for the whole call, 5 to 50 |

## Drafting from client messages

Off unless you set it up, and then off for each owner until they read what is sent and turn it on.
An owner pastes their client's message; the whole message and that project's included and
not-included lists go to the provider, which drafts extras. It never sets a price and never sends
anything: every draft has no price until a person types one.

To set it up, give `AI_PROVIDER=anthropic`, `AI_MODEL`, `AI_API_KEY`, `AI_COMPANY`, `AI_COUNTRY` and
`AI_RETENTION`, and keep `WEB_THREADS` at 4 or more. If something is missing, drafting stays off and
`init` names it. Take the country and retention sentence from the provider's current terms, and have
the notice and the privacy page reviewed before real client messages are sent. **Set a spending limit
with the provider too**: the app's counter is not a bill.

**Worst cost of one message**, tested request shape, `claude-haiku-5-5` at US$0.10 per million input
tokens and US$0.50 per million output tokens (provider's price list, 27 December 2026), at most 40,000
input and 4,000 output tokens, ₹95 to the dollar: **₹0.57** before tax. The defaults allow 100 messages
a month against ₹500, so at most about ₹57 is spent. Check the prices again when you change the model:
`AI_MAX_COST_INR` must be at or above its worst cost.

**Behind nginx**, a call may take longer than the usual limits: `deploy/nginx.conf` sets
`proxy_read_timeout 75s` for owner pages. `gunicorn.conf.py` lets a restart finish a call. At most two
calls run at once in the whole service.

**Trying it out** with no key and nothing leaving the computer:

    AI_PROVIDER=fake flask --app app init
    AI_PROVIDER=fake gunicorn -c gunicorn.conf.py 'app:create_app()'

Each line of the message becomes a made-up draft. It starts only with `PUBLIC_URL` as http on
`localhost`, `127.0.0.1` or `[::1]`, a loopback `BIND`, `PROXY_HOPS=0` and no `AI_API_KEY`, so it does
not run in Docker.

**Turning it off**: an owner does it in Settings, which also deletes their pasted messages. For the
whole service, empty `AI_PROVIDER` and restart; drafts already made stay, and `backup` still deletes
pasted text after 7 days.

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

## HTTPS and the reverse proxy

**Never expose gunicorn directly.** A proxy that buffers both requests and responses is
required. gunicorn gives one of its few threads to each connection for as long as it lasts, and
has no timeout for a slow body: a few slow senders, with no account, or a few slow readers of a
large page or download, would stall it for everyone. Keep `BIND` on `127.0.0.1` (with Docker,
publish to `127.0.0.1`).

nginx is the supported proxy. `deploy/nginx.conf` takes the whole request before the app is
called and the whole response off the app at once, times out slow senders and limits
connections per address. Responses hold client data and large ones wait in a file, so make its
private folder first, on the same encrypted disk as `DATA_DIR`:

    sudo install -d -o www-data -g www-data -m 700 /var/lib/vachandesk-proxy

Set `PUBLIC_URL` to the https address and `PROXY_HOPS=1`. To serve under a path, such as
`https://example.com/desk`, put the path in `PUBLIC_URL`; it works whether or not the proxy
strips the prefix (the nginx `location ~ /c/` block still matches). Keep the proxy's access
log off: a client link is a secret.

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

A backup has forgotten everything since it was made: a withdrawn or cut-off link, a changed
password, a signed-out thief. So a restore ends every session, password, recovery code and open
link.

1. Stop the app.
2. Set the old `DATA_DIR` aside.
3. In a new, empty `DATA_DIR`, put the backup as `data.db` and the saved `link.key`.
4. Run `flask --app app init`, then `flask --app app after-restore`. It prints the login names.
5. **Repeat deletions:** delete again any workspace deleted since the backup. The request log
   has a `workspace_deleted` line with its number:
   `sqlite3 $DATA_DIR/data.db "PRAGMA foreign_keys=ON; PRAGMA recursive_triggers=ON; DELETE FROM workspaces WHERE id=N;"`
6. Start the app.
7. For each owner, **after checking who is asking**, run `flask --app app reset-owner <login>`
   and give them the recovery code; they set a new password at `/recover`.
8. Tell each owner:
   - Home lists "Send these links again". Open each one, make a new version and send it.
   - Withdraw again anything they withdrew since the backup, before sending.
   - On an approved extra whose link they had cut off since the backup, press "This link
     reached the wrong person" again: approved pages stay readable after a restore. It gives a
     fresh link to send.
   - Set aside again any answer they had set aside since the backup: until then it counts again.
   - Anything agreed or added since the backup is gone and has to be entered again.

## Operator commands

- `flask --app app reset-owner <login name>` disables the old password and recovery code, signs
  that owner out everywhere and prints a new recovery code. **Check who is asking first**:
  whoever gets the code gets the workspace.
- `flask --app app after-restore` is for a restored database only (see Restore).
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
- A link shows that someone holding it said yes, not who. An owner can set aside an answer that
  was not their client's: it stops counting, but the record stays, old links and later versions
  say so, and the statement lists it. That makes misuse visible; it does not prevent it.
- Sign-in is limited per address, per name and per browser. A browser that has signed in before
  has its own allowance, so a stranger hammering a login name cannot lock its owner out there.
  A new browser can be locked out for up to an hour; the recovery code still works.

## Updating

Stop the app, run `flask --app app backup`, replace the code, install `requirements.txt`, run
`flask --app app init` (it copies the database before any migration), start. Migrations go
forward only; to go back, restore the copy. The app will not start if the database version and
the code differ.

## Renaming

The name is in `app/brand.py` only. Change it there, then rename the docs, the folder and the
files in `deploy/`. Cookies, the package and data files have neutral names. The stamp word
(PAKKA) is in `app/text/en.py`.
