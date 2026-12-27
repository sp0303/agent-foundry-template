# SmritiCare

A family's doctor-visit file: medicines and their history, reports, questions, a one-page
brief before a visit and a wrap-up after it. Python 3.11+, Flask, MongoDB. One server.
It gives no medical advice. Optionally, AI copies a prescription photo into a draft that a
person checks line by line.

## Run it on your own machine

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
flask --app smriticare init
gunicorn -c gunicorn.conf.py 'smriticare:create_app()'
```

Open http://localhost:8000. Data goes to `./data`. Run the commands from this folder.

### Try photo reading with made-up readings

No key and nothing sent. It runs only on your own computer, and every page says so.

```bash
AI_PROVIDER=fake flask --app smriticare init
AI_PROVIDER=fake gunicorn -c gunicorn.conf.py 'smriticare:create_app()'
```

Then turn it on under Family, and add a JPG or PNG prescription.

## Tests

```bash
pip install -r requirements-dev.txt
pytest --cov=smriticare
```

## Settings

All are environment variables. An invalid value stops start-up with one line saying why.

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `./data` (`/data` in Docker) | Uploads, temporary files, backups |
| `MONGO_URL` | `mongodb://127.0.0.1:27017` | MongoDB connection URL (never logged or shown) |
| `MONGO_DB` | `smriticare` | MongoDB database name |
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
| `GOOGLE_CLIENT_ID` | empty | Google OAuth 2.0 Web Client ID for Google Identity Services login |
| `ADMIN_EMAILS` | empty | Comma-separated verified Google emails allowed to use `/admin` (never need a sign-up code) |
| `GEMINI_API_KEY` | empty | API key for the assistant; empty turns the assistant off |
| `GEMINI_TEXT_MODEL` | `gemini-3.1-flash-lite` | Model used for assistant text replies |
| `GEMINI_SPEECH_MODEL` | `gemini-3.8-flash-lite-tts` | Model used for assistant voice playback |
| `GEMINI_LIVE_MODEL` | `gemini-3.8-live` | Model used for assistant live voice |
| `CHAT_DAILY` | `100` | Assistant text messages per person per day |
| `VOICE_SECONDS_DAILY` | `300` | Assistant voice seconds per person per day |
| `LIVE_STARTS_DAILY` | `8` | Live voice sessions per person per day |

## Reading prescription photos

Off unless you set it up, and then off for each family until its owner agrees to the notice.

| Variable | Default | Meaning |
|---|---|---|
| `AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY` | empty | All three or none. Providers: `anthropic` (and `fake`, alone) |
| `AI_COMPANY`, `AI_COUNTRY`, `AI_RETENTION` | empty | Who receives the photo, where, and how long they keep it. Shown to families. Off until all are filled; changing one asks every family again |
| `AI_FAMILY_DAILY` | `5` | Reads per family per day |
| `AI_MONTHLY_BUDGET_INR` / `AI_MAX_COST_INR` | `500` / `5` | Reads per month for everyone = budget / most one read can cost |
| `AI_TIMEOUT_S` | `40` | 5 to 50 seconds. Keep the proxy's 75 s for `/reports/<id>/read` |

It needs `WEB_THREADS` of at least 4. **Do not set a key in production before `check-slips` passes.**

**Set `AI_MAX_COST_INR` for your model.** A read sends one photo of at most 2000 pixels and
allows 2000 output tokens. At the prices below that is at most about ₹6 with `claude-opus-5-6`
and ₹3 with `claude-sonnet-5-6`, at about ₹90 to the dollar, so the default of 5 is too low for
Opus.

**Anthropic, as its documentation said on 27 December 2026.** Check again before you write the
notice; these are not promises of this app.

- Training: retained API data is not used to train models without your express permission
  ([API and data retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)).
- Retention: some models, Claude Opus 5.6 among them, require 30-day retention (same page). See the
  [commercial retention policy](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)
  for your account's terms; it was not checked here.
- Country: inference runs in any region by default (`global`); stored data is held in the US
  ([data residency](https://platform.claude.com/docs/en/manage-claude/data-residency)). The app
  does not ask for US-only inference, so `AI_COUNTRY` must say so truthfully.
- Price per million tokens, input / output: Opus 5.6 $4 / $20, Sonnet 5.6 $2 / $10
  ([pricing](https://platform.claude.com/docs/en/about-claude/pricing)).

**The accuracy check.** Collect at least 30 real slips, from different doctors, handwritten and
printed, with written permission that covers the provider. In one folder put the photos and
`expected.csv` (`file,name,strength,pattern,duration`, one row per medicine in slip order, typed by
one person and checked by another). On a separate installation:

```bash
flask --app smriticare check-slips /path/to/folder   # [--max-wrong 2] [--max-invented 0] [--max-missed 5]
```

It prints counts only and also lists slips not read by kind (`unreadable`, `cut or garbled`,
`timeout`, `other`). It passes only when at least 30 real slips were read, at most 10% of slips were
not read, there are no invented rows, at most 5% of expected rows were missed, and at most 2% of
expected rows have a wrong name, strength or timing. Blanks are acceptable, and slips not read count
in no percentage. Record the counts, model and date in `docs/slip-accuracy.md`, delete the photos,
and repeat after any change of model or instructions.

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

**nginx (or another proxy that buffers both requests and responses) is required**, because
gunicorn has only a few threads and each slow upload or download holds one until it ends, so
about ten of them stall the app. Never expose gunicorn to the internet, or to any network you
do not control: keep `BIND` on `127.0.0.1` (with Docker, publish `-p 127.0.0.1:8000:8000` as
above).

Use `deploy/nginx.conf.example`. Before starting it:

```bash
sudo install -d -o www-data -g www-data -m 700 /var/lib/smriticare-proxy
```

Buffered request and response bodies are written there and contain health data, so it must be
on the same encrypted disk as `DATA_DIR`. The example reads each body in full before the app
sees it, drops a body that stops for 15 seconds, allows 20 connections at once from one
address, allows 1 MB on forms and 26 MB on the two upload paths, and logs nothing about
invite links.

What the app does by itself: it refuses a form body over 1 MB from its declared length, caps
uploads at 25 MB, and throttles log-ins. It cannot cope with slow connections; that depends on
the proxy. The limits are per address, so someone using very many addresses can still use up
the proxy's connections.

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

Each backup is `DATA_DIR/backups/smriticare-<time>/`, with `families.jsonl.gz` (schema version,
family documents without sessions, and the family ID counter) and hard links to the uploaded files.
Links take little space **but share the disk**, so also copy the folder, encrypted, to another
machine in India. One way, with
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
2. Start against an empty MongoDB database and move the old `DATA_DIR` aside.
3. Run `flask --app smriticare restore /path/to/smriticare-<time>` (or pass `families.jsonl.gz`
   directly). It refuses to run if the database already contains families.
4. Run `flask --app smriticare init`.
5. Run `flask --app smriticare end-sessions`. It logs everybody out and withdraws open
   invites, so that an old session or link cannot come back to life. It also turns photo
   reading off for every family and deletes unsaved drafts, so that an opt-out is not undone;
   owners turn it on again. Then start the app.
6. **The backup also brings back old members, passwords and recovery codes.** Repeat
   everything done since the backup that took access or data away:
   - member removals and password resets by an owner,
   - `reset-owner`, and owners' password or recovery-code changes (ask them to change them again),
   - deletions of families, people and reports.

   The request logs show when these happened and for which family number: look for status 303
   on `/family/members/<int:user_id>/remove`, `.../reset-password`, `/family/delete`,
   `/people/<int:person_id>/delete`, `/account/password`, and status 200 on `/recover`. The
   logs do not say which member was removed: ask the family's owner.

## Operator commands

```bash
flask --app smriticare init                  # create or upgrade the database, tidy up
flask --app smriticare backup
flask --app smriticare restore <folder|file> # restore families.jsonl.gz (and uploads) into an empty DB
flask --app smriticare end-sessions         # after a restore; also turns photo reading off for everyone
flask --app smriticare check-slips <folder>  # accuracy check for photo reading
flask --app smriticare report [--signed-up-before 2027-01-31]
```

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
