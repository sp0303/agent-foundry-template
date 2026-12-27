# Task: Google login as the only login

Sponsor's decision, 27 Dec 2026. Comes after docs/task-mongodb.md.

## Flow
1. `/login` and `/join/<token>` show Google's own button (Google Identity Services, popup mode). The page carries a nonce made by the server and kept, hashed, in a
   short-lived HttpOnly cookie. A small script in app.js puts Google's ID token in a normal form and posts it with the CSRF value.
2. The server checks the token in `smriticare/google.py`: signature against Google's keys (PyJWT with `PyJWKClient`, keys cached, 5 second timeout), RS256 only,
   audience = `GOOGLE_CLIENT_ID`, issuer `https://accounts.google.com` or `accounts.google.com`, not expired (60 s leeway), `email_verified` true, a `sub`, and the nonce of this browser, once.
3. A known `sub` signs in. An unknown one on `/login` goes to a short page: family name, their name (from Google, can be changed) and the consent text to tick, as sign-up asks today. The checked
   identity waits on the server for 15 minutes (collection `pending_logins`, key hashed in a cookie), so Google is not asked twice. `OPEN_SIGNUP=0` needs a sign-up code there; ADMIN_EMAILS never need one.
4. An invite link: Google sign-in on the invite page, then their name and the consent; joins that family as today. A `sub` that is already in a family is told so, and nothing changes.
5. The account is found by `sub`, never by email. Email is refreshed at each sign-in.

## Data
`migrations/005_google.sql` (user_version 5) on users: rename login_name to google_sub (the unique index follows it), drop password_hash, recovery_hash and must_change_password, add `email TEXT`.
`migrate` drops the old MongoDB index. The app has never been live, so old accounts need no way in.

## Frozen interfaces
- `google.verify(credential, nonce)` -> {sub, email, name}; raises `google.Refused`. `google.signing_key(credential)` is the only function that touches the network, so tests replace just that and sign with their own key.
- `auth.fresh_google(credential)`: True when the token is for the signed-in person and passes `verify`.
- `db.by_sub(sub)`; `db.create_family` returns None when the sub exists. Two first sign-ins at once give one family.

## What goes
Password, recovery code, sign-up and recovery pages, temporary passwords, member password reset, their routes, texts, throttles and `reset-owner`. `/signup` redirects to `/login` and keeps `?code=`.
Deleting a family asks for the family name and a fresh Google sign-in. Restoring a backup still ends all sessions and open invites. Sign-in attempts stay limited per address (60 in 15 minutes).

## Headers
Only pages with the Google button widen the CSP: script-src `https://accounts.google.com/gsi/client`; frame-src and connect-src `https://accounts.google.com/gsi/`; style-src `https://accounts.google.com/gsi/style`,
and use `Referrer-Policy: strict-origin-when-cross-origin`. Every other page keeps today's headers exactly. No `unsafe-inline`.

## Tests
Wrong audience, issuer, signature, algorithm (`none`, HS256), expired, unverified email, missing, used or another browser's nonce never sign in. Same `sub` with a new email stays the same person; same email with another `sub` does not get in.
`next` stays safe. Two first sign-ins at once. Codes. An invite used twice, expired, or by someone already in a family. Headers on login against all other pages. Nothing from the token is logged. conftest signs in with `Browser(app).signup(login=..., family=...)`, which now makes a signed test token, so other tests keep working.
