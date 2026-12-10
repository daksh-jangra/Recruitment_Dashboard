# 4. Secrets

Every password and secret the system uses: where it lives, how it is made,
and who holds it.

**Rules (from the phase 4 rules)**

- Secrets are never in git, never in chat, email, screenshots or reports.
- Secrets are held by company staff: **the Boss and the admin manager**.
  The intern who built the system holds none of them after leaving.
- Each one is kept in `<PASSWORD_MANAGER>` (to be decided by the company), so
  that both holders can reach it.
- Never print a secret on screen. To move one, copy it straight to the
  clipboard (below).

---

## The list

| # | Secret | Where it lives | How it is made | Who holds it |
|---|---|---|---|---|
| 1 | SSH key for the dashboard server | Private key on each holder's own computer. The server only has the public half (`~/.ssh/authorized_keys`) | Each person runs `ssh-keygen -t ed25519` on their computer and sends only the `.pub` file to the hosting company or an existing holder | Boss, admin manager (one key each) |
| 2 | Hosting company control panel login | Hosting company's website | Given by the hosting company | Boss, admin manager |
| 3 | Database root password (`DB_ROOT_PASSWORD`) | `/opt/recruitment/local-frappe/.env` on the dashboard server | `init-env.sh` (guide 1, step 5), random | Boss, admin manager |
| 4 | Administrator password (`FRAPPE_ADMIN_PASSWORD`) | Same `.env`, and inside the dashboard database | `init-env.sh`, random | Boss, admin manager |
| 5 | Delivery signing secret (HMAC) | Dashboard: `RECRUITMENT_INGEST_HMAC_SECRET` in the same `.env`. Website: `/etc/sqf-application-form.env` | `init-env.sh`, random, 64 characters. The website gets a copy (guide 3, step 3) | Boss, admin manager |
| 6 | Site database password and encryption key | `site_config.json` inside the dashboard's Docker volume (`sites/<DASHBOARD_HOST>/site_config.json`) | `bench new-site` (guide 1, step 10), random | Stored in every backup (guide 7). Holders keep a copy of the encryption key |
| 7 | `careers@seqfast.com` mailbox password | Inside the dashboard database, encrypted with the key in #6 | Set by the mail administrator in cPanel when the mailbox is created | Mail administrator, Boss, admin manager |
| 8 | Each HR person's own password | Inside the dashboard database (only a scrambled form) | Each person sets their own (guide 5) | That person only |
| 9 | Backup encryption passphrase | `/root/sqf-backup-passphrase` on the dashboard server | `openssl rand -hex 32` (guide 7) | Boss, admin manager. **Without it, the backups cannot be opened** |
| 10 | Backup destination login | `/root/.config/rclone/rclone.conf` on the dashboard server | From the backup provider when the destination is chosen (guide 7) | Boss, admin manager |
| 11 | GoDaddy account (DNS) | GoDaddy | Existing account | Whoever holds it today; confirm both holders can reach it |
| 12 | WordPress admin logins | Website | Existing | Website owner |
| 13 | GitHub repository access | GitHub | Moving to a company-owned account (checkpoint 8) | Boss, admin manager |

Not a secret to look after: the Let's Encrypt account key in
`/etc/letsencrypt` (certbot manages it), and `HIRING_TEST_PASSWORD` in
`.env` (made by `init-env.sh` but not used on the server).

---

## Step 1. Check the settings file is private

On the dashboard server:

```bash
cd /opt/recruitment/local-frappe && stat -c '%a %U' .env && git -C /opt/recruitment check-ignore -q local-frappe/.env && echo "ignored by git"
```

**Check it worked:** prints `600 <SSH_USER>` and `ignored by git`.

## Step 2. Copy each secret into the password manager

Do this once, after guide 1, from a Mac. Each command copies one value
straight to the clipboard. Nothing is shown on screen.

**(laptop)** database root password:

```bash
ssh <SSH_USER>@<SERVER_IP> "grep '^DB_ROOT_PASSWORD=' /opt/recruitment/local-frappe/.env | cut -d= -f2-" | tr -d '\n' | pbcopy
```

Paste it into a new entry in `<PASSWORD_MANAGER>`, then clear the clipboard:

```bash
pbcopy < /dev/null
```

Repeat with `FRAPPE_ADMIN_PASSWORD` and `RECRUITMENT_INGEST_HMAC_SECRET` in
place of `DB_ROOT_PASSWORD`.

The site encryption key (#6):

```bash
ssh <SSH_USER>@<SERVER_IP> "cd /opt/recruitment/local-frappe && docker compose exec -T backend cat sites/<DASHBOARD_HOST>/site_config.json" | python3 -c 'import json, sys; print(json.load(sys.stdin)["encryption_key"], end="")' | pbcopy
```

The backup in guide 7 also holds this key. The point is that a copy exists
outside the server too.

**Check it worked:** in `<PASSWORD_MANAGER>` each entry has a value of the
expected length (the three `.env` values are 64 characters). Both holders can
open the entries.

On Windows or Linux, use `clip` or `xclip -selection clipboard` in place of
`pbcopy`.

## Step 3. Give the website server its copy of the signing secret

This is guide 3, step 3. Copy the secret to the clipboard as in step 2
(`RECRUITMENT_INGEST_HMAC_SECRET`), paste it into the file on the website
server, then clear the clipboard.

**Check it worked:** the lengths match. On the dashboard server:

```bash
grep '^RECRUITMENT_INGEST_HMAC_SECRET=' /opt/recruitment/local-frappe/.env | cut -d= -f2- | tr -d '\n' | sha256sum | cut -c1-12
```

On the website server:

```bash
sudo sh -c '. /etc/sqf-application-form.env; printf "%s" "$SQF_INGEST_HMAC_SECRET"' | sha256sum | cut -c1-12
```

Both print the same 12 characters (a fingerprint, not the secret). If they
differ, the dashboard refuses every application with code 401 and the form
keeps retrying.

## Step 4. Check no secret is in git

On the dashboard server (the secrets never leave it for this check):

```bash
cd /opt/recruitment && git grep -l -F -f <(grep -E '^(DB_ROOT_PASSWORD|FRAPPE_ADMIN_PASSWORD|RECRUITMENT_INGEST_HMAC_SECRET)=' local-frappe/.env | cut -d= -f2-) $(git rev-list --all) | wc -l
```

**Check it worked:** prints `0` (none of the three is in any file, in any
version of the project).

## Step 5. When a holder changes

When someone leaves or a new holder joins:

1. Remove the leaver's SSH public key from `~/.ssh/authorized_keys` on the
   dashboard server; add the new person's.
2. Remove the leaver from `<PASSWORD_MANAGER>`, the hosting control panel,
   GoDaddy and GitHub.
3. If the leaver had an HR account, disable it (guide 5, step 4).

**Check it worked:** the leaver's SSH login is refused:
`grep -c '<part of their key comment>' ~/.ssh/authorized_keys` prints `0`.
