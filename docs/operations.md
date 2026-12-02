# Operations: running Orderline for a pilot

This is the runbook for one server that takes real calls for one or a few restaurants. Everything here uses the files in
`deploy/`. Commands assume the app lives in `/opt/orderline`, its data in `/var/lib/orderline`, its settings in
`/etc/orderline/orderline.env`, and a system user `orderline`. Adjust the paths in the units if yours differ.

Nothing in this runbook has been run against a real server yet: the first install is also the first test of these steps.
Write down every place it differs.

## What runs

```
phone -> Twilio -> https (Caddy, TLS) -> 127.0.0.1:8170 Orderline  -> 127.0.0.1:11434 Ollama (language model)
                                                                  -> 127.0.0.1:5000  Piper (German voice)
                                                                  in the app: faster-whisper, Kokoro, Silero
          staff browser -> Caddy (board restricted by IP) -> Orderline login
          Twilio's REST API <- Orderline (move a call to the staff phone, SMS tickets)
```

Only `/twilio/*`, the login page (with its static files and `/api/login`) and a bare `/health` are public. See `deploy/Caddyfile`.

## First install

1. **Server.** An EU machine with a GPU for acceptable reply times (CPU-only is likely too slow, see the plan). Linux with systemd.
2. **User and folders.**
   ```bash
   sudo useradd --system --create-home --shell /usr/sbin/nologin orderline
   sudo mkdir -p /opt/orderline /var/lib/orderline /etc/orderline && sudo chown orderline: /opt/orderline /var/lib/orderline
   sudo git clone <repo> /opt/orderline && cd /opt/orderline && sudo -u orderline uv sync --extra voice --extra gpu
   ```
3. **Speech models** (a deliberate download, about 890 MB; the app never downloads by itself):
   `sudo -u orderline uv run python -m orderline.voice.models --download`, then `ollama pull qwen3.5:4b` (or the model in `ORDERLINE_OLLAMA_MODEL`).
4. **Settings.** `sudo install -m 0640 -o root -g orderline deploy/orderline.env.example /etc/orderline/orderline.env`, then fill in the domain, the
   menu path, the Twilio values and the staff phone. Never put this file in git.
5. **Services.**
   ```bash
   sudo cp deploy/systemd/*.service deploy/systemd/*.timer /etc/systemd/system/ && sudo systemctl daemon-reload
   sudo systemctl enable --now orderline-ollama orderline-piper orderline
   ```
   `orderline` only counts as started when it is ready (the app warms the models; `orderline.warmup --wait` waits for `/health/detail`).
6. **Caddy.** Install Caddy, copy `deploy/Caddyfile` to `/etc/caddy/Caddyfile`, put `ORDERLINE_DOMAIN=...` and `BOARD_ALLOW_IPS="..."` in
   `/etc/caddy/orderline.env` (and `EnvironmentFile=` it in Caddy's unit), `sudo systemctl reload caddy`. Open ports 80 and 443 only.
7. **Backups.** `restic` installed; `deploy/backup/backup.env.example` to `/etc/orderline/backup.env`; a long random password in
   `/etc/orderline/restic-password` (keep a copy in a password manager: without it the backups are unreadable);
   `sudo systemctl enable --now orderline-backup.timer orderline-drill.timer`; run `sudo systemctl start orderline-backup` and then
   `sudo systemctl start orderline-drill` once, now.
8. **Check.** On the server: `curl -s localhost:8170/health/detail | python -m json.tool` should say `"ok": true` (warnings about
   a missing backup or drill disappear after step 7). From outside: `https://<domain>/health` answers `{"ok": true}`, and
   `https://<domain>/health/detail` answers 404.

## Onboarding a restaurant

1. **Menu.** Get the menu as text (typed, or from the PDF). `uv run python -m orderline.menu_import dump.txt --name "..." --city "..." --language de -o menus/<name>.yaml`
   writes a draft. Open it and settle every `TODO`: the other-language names, synonyms, the greeting (and `{recording}` placeholder), the
   facts the agent may state (hours, address, allergens), options per dish, combos and choices, item numbers if the printed menu has them.
2. **Opening hours.** The `hours:` block: weekly intervals per day, and `exceptions` for holidays and short days. The agent refuses orders
   out of hours and quotes the next opening; the app refuses to start without hours.
3. **Check it.** `uv run python -m orderline.menu_check menus/<name>.yaml` lists every missing translation or synonym and every `TODO`; it
   must say `OK`. It is the same check the production start-up makes.
4. **Staff phone and SMS.** In `orderline.env`: `ORDERLINE_STAFF_PHONE` (the restaurant's phone that rings when a caller needs a person,
   when all lines are busy or when the agent fails), `ORDERLINE_STAFF_SMS_TO` (a mobile for SMS tickets), `ORDERLINE_TWILIO_NUMBER`.
5. **Twilio number.** Buy or port the number (a German number needs the regulatory bundle; a Spanish one for Spain). In the Twilio console, for
   that number, set **A call comes in: Webhook, POST, `https://<domain>/twilio/voice`** and **Primary handler fails: `https://<domain>/twilio/fallback`**
   (POST). Media Streams must be enabled on the account. Put `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN` in `orderline.env` and set
   `ORDERLINE_PUBLIC_URL=https://<domain>`. Twilio signs every request; a wrong token or URL shows up as 403 in the logs.
6. **Staff users.** `sudo -u orderline uv run python -m orderline.users add maria` (asks for the password, at least 10 characters); `--admin`
   for the one or two people who may delete a caller's data. Each user picks the board language in the top bar.
7. **Restart with the new menu and settings** (use drain mode, below), then check `/health/detail` is ok again.
8. **Smoke test.** From the board, "Place a test call" (browser). Then call the number from a phone: order, change something, confirm; see
   the call in "Call review". Ask for a person and check the staff phone rings. Then work through `docs/testing/`.

## Looking after it

- **Is it up?** An uptime monitor should call `https://<domain>/health` (public, minimal) and a check on the server itself should run
  `curl -fsS localhost:8170/health/detail` every minute and alert on a failure: it returns 503 with the reason when the agent cannot take a
  call (model, voice or warm-up), and lists warnings (no backup in 36 hours, no drill in 45 days). A caller who reaches an unhealthy
  agent is put through to the restaurant, so a failure is an alarm, not a silent outage.
- **Logs.** `journalctl -u orderline -f`. INFO level; phone numbers and caller names are redacted before they are written.
- **Staff alerts.** The board beeps (if "Alerts" is on) for callers who need a person and for orders waiting for Accept or Reject.
- **Data retention** runs inside the app every day (recordings 7 days, transcripts and call records 30, orders 90; see `.env.example`).
  `uv run python -m orderline.privacy purge` runs it now.
- **A caller asks for their data to be deleted.** Board, "Privacy" (admins), or
  `uv run python -m orderline.privacy delete-phone +49... [--yes]` (without `--yes` it only shows what would go). Backups age out within 14 days.

## Restart without cutting anyone off (drain mode)

```bash
cd /opt/orderline
sudo -u orderline uv run python -m orderline.drain on      # new callers are put through to the restaurant
sudo -u orderline uv run python -m orderline.drain wait    # until no call is on the line (gives up after 15 minutes)
sudo systemctl restart orderline                           # returns when the models are warm
sudo -u orderline uv run python -m orderline.drain off
curl -s localhost:8170/health/detail | python -m json.tool # ok: true
```

If `wait` times out, decide: wait longer, or restart anyway and accept that the remaining calls drop (their callers call back).
Drain mode is a flag file (`/var/lib/orderline/drain`), so it survives a restart: do not forget `off`. `/health/detail` shows `"draining"`.

## Deploying a new version, and rolling back

1. `sudo systemctl start orderline-backup` (a fresh backup first).
2. `cd /opt/orderline && sudo -u orderline git fetch --tags && sudo -u orderline git checkout <tag>`; `sudo -u orderline uv sync --extra voice --extra gpu`.
3. Run `uv run pytest -q` and `uv run python -m orderline.evaluate --engine scripted --lang all` (both must pass) and `uv run python -m orderline.menu_check menus/<name>.yaml`.
4. Restart in drain mode (above). Make one test call.
5. **Rollback:** `git checkout <previous tag>`, `uv sync`, restart in drain mode. Database changes are additive (new columns are added on start), so an older
   version still opens the database; if a release ever says otherwise in its notes, restore the backup from step 1 instead (below).
   Keep the tag of the running version in a note next to the server.

## Backups, restore and the drill

- **What:** the nightly timer snapshots `orderline.db` and `users.db` with SQLite's online-backup API (safe while calls run) and sends them to the EU
  restic repository, encrypted on this machine. Recordings are not backed up. Backups older than 14 days (`BACKUP_KEEP_WITHIN`) are pruned.
- **Look:** `sudo -u orderline bash -c 'set -a; . /etc/orderline/backup.env; restic snapshots'`.
- **The drill** (`orderline-drill.timer`, monthly, and by hand after any change to backups): restores the latest backup to a temporary folder,
  checks both databases (integrity check, row counts against the manifest), checks the backup is less than 36 hours old, and runs `restic check` on a
  sample. A failure means the backups cannot be trusted: fix it the same day. The result shows up in `/health/detail` (`drill_age_hours`).
- **Restore into the live system** (disaster, or a bad release that changed data):
  ```bash
  set -a; . /etc/orderline/backup.env; set +a
  sudo -u orderline deploy/backup/restore.sh latest /var/tmp/restore     # restores and verifies, touches nothing live
  sudo -u orderline uv run python -m orderline.drain on; sudo systemctl stop orderline
  cp /var/lib/orderline/orderline.db /var/lib/orderline/orderline.db.before-restore      # keep what is there
  cp <restored folder>/orderline.db <restored folder>/users.db /var/lib/orderline/ && rm -f /var/lib/orderline/*.db-wal /var/lib/orderline/*.db-shm
  sudo systemctl start orderline; sudo -u orderline uv run python -m orderline.drain off
  ```
  Orders taken since the backup are lost: check the Twilio call logs and tell the restaurant.

## Rotating keys and secrets

| Secret | Where | How to rotate |
|---|---|---|
| Twilio Auth Token | `orderline.env`, Twilio console | Create the secondary token in the console, put it in `orderline.env`, restart in drain mode, then promote it and delete the old one. Calls in flight at the restart are the only ones affected. |
| `ORDERLINE_STREAM_SECRET` (if set) | `orderline.env` | Change it and restart; tokens are valid for 2 minutes, so only a call being connected at that moment fails. If unset, the stream secret is derived from the Twilio token and rotates with it. |
| Staff passwords | `users.db` | `python -m orderline.users set-password <name>` (ends that user's sessions); `disable` for someone who leaves. |
| restic repository password | `/etc/orderline/restic-password` | `restic key add`, switch the file to the new password, `restic key remove` the old one; run the drill. |
| Storage keys (`AWS_*`) | `backup.env` | Create the new key at the storage provider, update the file, run `systemctl start orderline-backup`, delete the old key. |
| OpenAI key (only with the realtime engine) | `orderline.env` | Replace, restart in drain mode. |
| TLS certificates | Caddy | Automatic. Check `journalctl -u caddy` if the domain's certificate expires within 14 days. |
| An exposed `orderline.env` | everywhere | Treat every secret in it as lost: rotate all of the above the same day. |

## When something is wrong

| Symptom | Look at | Likely cause |
|---|---|---|
| Callers reach the restaurant instead of the agent | `/health/detail` (503 and its `checks`) | Ollama or Piper down, models not downloaded, warm-up failed, or drain mode left on |
| 403 on `/twilio/voice` in the log | Twilio console debugger | Wrong `TWILIO_AUTH_TOKEN` or `ORDERLINE_PUBLIC_URL` (it must be the exact public https URL) |
| Media stream closes at once | `journalctl -u orderline` | Signature or token check: the number's webhook must point at this server; if Twilio's WebSocket signature is computed differently than assumed, set `ORDERLINE_STREAM_REQUIRE_SIGNATURE=0` (the token stays required) and tell the developers |
| Board is unreachable from the restaurant | Caddy `BOARD_ALLOW_IPS` | The restaurant's public address changed |
| Everyone is logged out after a restart | the data folder | `users.db` was lost: restore it from the backup |
| Replies are slow | `/health/detail`, board latency chart | GPU busy or missing (`ORDERLINE_WHISPER_DEVICE`), model too large, too many calls at once |
| App will not start in production | `journalctl -u orderline` | The menu is incomplete (it lists what): run `menu_check`. Or no `hours:` |
