# SmritiCare

A family's doctor-visit file: medicines and their history, reports, questions, a one-page
brief before a visit and a wrap-up after it. Python 3.11+, Flask, SQLite. One server.
It gives no medical advice.

## Run it on your own machine

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
flask --app smriticare init
gunicorn -c gunicorn.conf.py 'smriticare:create_app()'
```

Open http://localhost:8000. Data goes to `./data`. Run the commands from this folder.

## Tests

```bash
pip install -r requirements-dev.txt
pytest --cov=smriticare
```

## Settings

All are environment variables. An invalid value stops start-up with one line saying why.

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `./data` (`/data` in Docker) | Database, uploads, backups |
| `PUBLIC_URL` | `http://localhost:8000` | The exact address people open, for example `https://example.in/smriticare`. Its path is the URL prefix, `https` turns on secure cookies and HSTS, and invite links are built from it |
| `PROXY_HOPS` | `0` | Reverse proxies in front (usually 1). **Set it behind a proxy**, or everyone appears to come from one address and shares one log-in throttle |
| `BIND` | `127.0.0.1:8000` (`0.0.0.0:8000` in Docker) | gunicorn address |
| `WEB_WORKERS` / `WEB_THREADS` | `2` / `4` | gunicorn |
| `APP_TZ` | `Asia/Kolkata` | Time zone for "today", visit dates and times |
| `OPEN_SIGNUP` | `1` | `0` means a sign-up code is needed. With `0` and no codes, nobody can sign up |
| `SIGNUP_CODES` | empty | `CODE:channel,CODE:channel`. Codes are 4-40 of `A-Z 0-9 -`; channel labels 1-30 of `a-z 0-9 -` |
| `PLANS_JSON` | `{"free":{"people":5,"storage_mb":300}}` | Limits per plan; `free` must exist |
| `OPERATOR_NAME`, `OPERATOR_CONTACT`, `OPERATOR_COUNTRY` | empty | Shown in the consent text and on the privacy page, including for complaints. Fill them in before anyone else signs up |
| `MIN_FREE_MB` | `500` | Uploads stop before free disk falls under this |
| `BACKUP_DAYS` | `7` | Backups older than this are deleted |
| `MAX_RECORDS` | `2000` | Most records of one kind a family can hold (visits, medicines, history entries, questions, reports and so on) |

## Deploy

Always serve it over HTTPS: it holds health data, and the copy button needs HTTPS too.

### With systemd

```bash
sudo useradd --system --home /var/lib/smriticare --shell /usr/sbin/nologin smriticare
sudo install -d -o smriticare -g smriticare -m 700 /var/lib/smriticare
sudo install -d /opt/smriticare /etc/smriticare
sudo cp -r smriticare gunicorn.conf.py requirements.txt /opt/smriticare/
sudo python3.11 -m venv /opt/smriticare/venv
sudo /opt/smriticare/venv/bin/pip install -r /opt/smriticare/requirements.txt
sudo install -m 640 -g smriticare deploy/env.example /etc/smriticare/env   # then edit it
sudo cp deploy/smriticare.service /etc/systemd/system/
sudo systemctl enable --now smriticare
```

### With Docker

```bash
docker build -t smriticare .
docker run -d --name smriticare --restart unless-stopped \
  -p 127.0.0.1:8000:8000 -v smriticare-data:/data \
  -e PUBLIC_URL=https://smriticare.example -e PROXY_HOPS=1 \
  -e OPERATOR_NAME="..." -e OPERATOR_CONTACT="..." -e OPERATOR_COUNTRY="..." \
  smriticare
```

### HTTPS proxy (required)

**Never expose gunicorn to the internet, or to any network you do not control.** A few dozen
clients that send a request body very slowly occupy all its threads, without an account, and
the service stops answering. Keep `BIND` on `127.0.0.1` (with Docker, publish
`-p 127.0.0.1:8000:8000` as above) and put a buffering proxy in front.

Use `deploy/nginx.conf.example`. Before starting it:

```bash
sudo install -d -o www-data -g www-data -m 700 /var/lib/smriticare-proxy
```

Buffered request and response bodies are written there and contain health data, so it must be
on the same encrypted disk as `DATA_DIR`. The example reads each body in full before the app
sees it, drops a body that stops for 15 seconds, allows 20 connections at once from one
address, allows 1 MB on forms and 26 MB on the two upload paths, and logs nothing about
invite links.

**Caddy versions.** The example works as shipped on current Caddy (checked on 2.11.9). Ubuntu 24.04's package is
2.6.2, which rejects `request_buffers`. There, make two edits: in the last `handle` block replace
`request_buffers 256KiB` with this line, and delete the `request_buffers` line in the `handle @upload` block.

```
            buffer_requests
```

Run `caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile` after editing.

`deploy/Caddyfile.example` also buffers bodies and has read timeouts (a whole body in 120 s),
but stock Caddy **cannot limit connections per address**. With Caddy, add that limit in the
firewall, for example:

```bash
sudo iptables -A INPUT -p tcp --syn --dport 443 -m connlimit --connlimit-above 20 --connlimit-mask 32 -j REJECT
```

What the app does by itself: it refuses a form body over 1 MB from its declared length, caps
uploads at 25 MB, and throttles log-ins. It cannot stop slow connections; that depends on the
proxy. The limits are per address, so someone using very many addresses can still use up the
proxy's connections.

A URL prefix works whether or not the proxy strips it. `/healthz` answers 200 when the
database and data directory are usable.

### Logs

The app writes one line per request to stderr: time, address, user and family numbers,
route pattern, status, duration. No paths, names or typed values. **Keep logs for 180 days**,
which is what the privacy page says. With journald:
`MaxRetentionSec=180day` in `/etc/systemd/journald.conf`. With Docker, send them to
journald (`--log-driver journald`) or rotate them to the same limit.

### Disk encryption

The database and uploads are not encrypted by the app. Put `DATA_DIR` on an encrypted disk
(your provider's encrypted volume, or LUKS).

## Backups

Run nightly with cron, as the service user. It is safe while the app runs.

```cron
15 2 * * *  cd /opt/smriticare && set -a && . /etc/smriticare/env && set +a && venv/bin/flask --app smriticare backup
```

Put it in the service user's crontab (`sudo crontab -u smriticare -e`). Docker:
`docker exec smriticare flask --app smriticare backup`.

Each backup is `DATA_DIR/backups/smriticare-<time>/`, with a copy of the database and hard
links to the uploaded files. Links take little space **but share the disk**, so also copy
the folder, encrypted, to another machine in India. One way, with
[age](https://github.com/FiloSottile/age), keeping the same age limit on the other side:

```bash
cd /var/lib/smriticare/backups
latest=$(ls -d smriticare-* | tail -1)
tar -c "$latest" | age -r age1yourpublickey | ssh backup@other-host "cat > $latest.tar.age"
ssh backup@other-host "find . -name 'smriticare-*.tar.age' -mtime +7 -delete"
```

Keep the private key off both servers.

### Restore

1. Stop the app.
2. Move the old `DATA_DIR` aside.
3. Make a new `DATA_DIR` and **copy** (do not move or link) the backup's `smriticare.db`
   and `uploads/` into it. Give it to the service user.
4. Run `flask --app smriticare init`.
5. Run `flask --app smriticare end-sessions`. It logs everybody out and withdraws open
   invites, so that an old session or link cannot come back to life. Then start the app.
6. **The backup also brings back old members, passwords and recovery codes.** Repeat
   everything done since the backup that took access or data away:
   - member removals and password resets by an owner,
   - `reset-owner`, and owners' password or recovery-code changes (ask them to change them again),
   - deletions of families, people and reports.

   The request logs show when these happened and for which family number: look for status 303
   on `/family/members/<int:user_id>/remove`, `.../reset-password`, `/family/delete`,
   `/people/<int:person_id>/delete`, `/account/password`, and status 200 on `/recover`. The
   logs do not say which member was removed: ask the family's owner. To delete a whole family
   yourself, with SQLite: `PRAGMA foreign_keys=ON; DELETE FROM persons WHERE family_id=N;
   DELETE FROM families WHERE id=N;` and then run `init`, which removes its files.

## Operator commands

```bash
flask --app smriticare init                  # create or upgrade the database, tidy up
flask --app smriticare backup
flask --app smriticare end-sessions         # after a restore
flask --app smriticare reset-owner <login>   # owner lost both password and recovery code
flask --app smriticare report [--signed-up-before 2027-01-31]
```

**`reset-owner`: check who is asking first** (call them back on a number you already know).
It prints a temporary password and a new recovery code once, ends the owner's sessions and
refuses a member's login.

**`report`** prints, per sign-up channel: families, first brief opened, first wrap-up,
second member joined, and second visit's brief opened within 90 days of sign-up. Counts
only. Deleted families are not counted. `--signed-up-before` leaves out families too new to
have had their 90 days.

## Updating

Back up, replace the code (or rebuild the image), and restart. `init` runs before start,
copies an existing database to `backups/pre-<version>-<time>.db` before a schema change, and
applies it. Migrations only go forward; to go back, restore the copy.

## Before strangers sign up

Fill in the operator settings, turn on disk encryption, test a restore, and get legal advice
on the consent text and on the 2027 data-protection rules, which may require keeping some
data longer than this app does.
