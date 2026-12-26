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
sudo cp deploy/env.example /etc/smriticare/env && sudo chmod 600 /etc/smriticare/env   # then edit it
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

### HTTPS proxy

Use `deploy/Caddyfile.example` or `deploy/nginx.conf.example`. Both allow 26 MB request
bodies and keep the proxy's access log off, because a path can hold an invite token. A
prefix works whether or not the proxy strips it. `/healthz` answers 200 when the database
and data directory are usable.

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

(The user running it must be able to read `/etc/smriticare/env`.) Docker:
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
4. Run `flask --app smriticare init`, then start the app.
5. **Delete again any family that was deleted after that backup.** The logs show each one:
   a `POST /family/delete` line with status 303 and its family number. The quickest way is
   to ask the owner to do it again, or to remove that family with SQLite
   (`PRAGMA foreign_keys=ON; DELETE FROM persons WHERE family_id=N; DELETE FROM families WHERE id=N;`)
   and then run `init`, which removes its files.

## Operator commands

```bash
flask --app smriticare init                  # create or upgrade the database, tidy up
flask --app smriticare backup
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
