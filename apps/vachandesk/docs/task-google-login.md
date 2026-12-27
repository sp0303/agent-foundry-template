# Task: Google login as the only login

Sponsor's decision, 27 Dec 2026. Comes after docs/task-mongodb.md. The client's approval link still needs no login.

## Flow
1. `/login` shows Google's own button (Google Identity Services, popup mode, so only an authorised JavaScript origin is needed). The page
   carries a nonce made by the server and kept, hashed, in the short-lived HttpOnly cookie that already holds the anonymous CSRF value.
2. Google gives the browser an ID token. A small script in app.js puts it in a normal form and posts it to `POST /login` with the CSRF value.
3. The server checks the token in `app/google.py`: signature against Google's keys (PyJWT with `PyJWKClient`, keys cached, 5 second timeout), RS256 only,
   audience = `GOOGLE_CLIENT_ID`, issuer `https://accounts.google.com` or `accounts.google.com`, not expired (60 s leeway), `email_verified` true, a
   `sub`, and the nonce of this browser. The nonce works once.
4. A known `sub` signs in. An unknown one gets a new workspace and goes to setup. When `OPEN_SIGNUP=0`, a new workspace needs a sign-up code,
   asked on the login page; a known account never needs one. Codes still set the channel.
5. The account is found by `sub`, never by email. Email and name are refreshed at each sign-in.

## Data
`migrations/004_google.sql` (user_version 4), with ALTER TABLE on workspaces: rename login_name to google_sub (SQLite carries it into the triggers), drop
password_hash and recovery_hash, add `email TEXT` and `owner_name TEXT`. On the MongoDB document the top-level `login_name` becomes `google_sub`,
with the unique index; `migrate` drops the old index. The app has never been live, so old accounts need no way in.

## Frozen interfaces
- `google.verify(credential, nonce)`: `{sub, email, name}`; raises `google.Refused`. `google.signing_key(credential)` is the only function that
  touches the network, so tests replace just that and sign tokens with their own key.
- `auth.sign_in(response, profile, channel)`: `workspace_id`, or None when a code is needed.
- `db.create_workspace(values)` returns None when the google_sub exists; two first sign-ins at once give one workspace and both get in.
- `auth.fresh_google(credential)`: True when the token is for the signed-in owner and passes `verify`.

## What goes
Password, recovery code, sign-up and recovery pages, their routes, texts, throttles, devices collection, `reset-owner`, `/settings/password`, `/settings/recovery-code`.
`/signup` redirects to `/login` and keeps `?code=`. Deleting a workspace asks for the business name and a fresh Google sign-in instead of a password.
`after-restore` ends all sessions and cuts open links as now. Sign-in attempts stay limited per address (60 in 15 minutes).

## Headers
Only pages with the Google button widen the CSP: script-src `https://accounts.google.com/gsi/client`; frame-src and connect-src
`https://accounts.google.com/gsi/`; style-src `https://accounts.google.com/gsi/style`. The same pages use `Referrer-Policy: strict-origin-when-cross-origin`.
Every other page, and every client page, keeps today's headers exactly. No `unsafe-inline` anywhere.

## Screens
Look "The Stack", as in design/spec.md. Login: the name, one line on what the app does, the Google button, "Your clients never need to sign in.", the
privacy link. States: Google not set up, script blocked or offline, refused token, code needed, too many tries. Settings shows the Google
email. The privacy page says what is stored from Google: id, name and email. The specification follows in design/spec.md.

## Tests
A wrong audience, issuer, signature, algorithm (`none`, HS256), expired, unverified email, missing or used nonce, or another browser's nonce never
signs in. The same `sub` with a new email stays the same workspace; the same email with another `sub` does not get in. `next` stays safe. Two first
sign-ins at once. Codes. Headers on login against all other pages. Nothing from the token is logged. conftest signs in with `Owner(app, sub=..., business=...)`.
