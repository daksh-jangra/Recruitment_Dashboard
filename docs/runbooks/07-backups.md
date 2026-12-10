# 7. Backups

Every day the dashboard's data is copied, encrypted, and sent off the
server. Copies are kept 30 days. Before go-live, one restore is rehearsed.

**What is backed up**

- The database (applications, stages, interviews, audit log, accounts).
- All uploaded files, public and private (CVs, certificates, photos,
  application record PDFs).
- The site's settings file (it holds the encryption key, without which the
  stored mailbox password cannot be read after a restore).
- The stack's `.env` file (the passwords and the delivery secret).

The website's outbox is not included: applications wait there only until
they are delivered.

**Decision needed first: where do the backups go?**

Not chosen yet. Note that on 2026-12-04 the manager dropped a built-in backup
feature and chose to rely on the hosting company's backups. This guide
follows the newer request (daily, encrypted, off the server, 30 days). Pick
one of these:

| Option | What it is | Good | Watch out |
|---|---|---|---|
| A. Hosting company's server backups | The VPS company copies the whole server | Nothing to set up on our side | Must get in writing: how often, how long kept, where, encrypted or not, and how to restore. Usually stored by the same company, so not fully "off" the provider. A whole-server copy may catch the database mid-write |
| B. Cloud storage bucket (for example AWS S3 in Mumbai, Backblaze B2, Wasabi, Cloudflare R2) | A paid storage account; the server sends the encrypted file there every night | Off the server and off the provider; cheap at this size; can be set to delete after 30 days by itself | Needs a company account, a card for billing, and one more login to hold (guide 4, #10) |
| C. Company Google Drive or similar, if the company has one | Same idea as B, into a company drive folder | Uses something the company may already pay for | Personal accounts must not be used; ties backups to one person's login |
| D. Another company server | Copy over SSH to a different server | No new account | The existing servers are shared or too small (2026-12-10), and the live website server must not be used |

Option A can also be used **together with** B or C.

The steps below use **rclone**, one tool that can send to B, C or D. For A,
skip steps 2, 4 and 5 and get the hosting company's terms in writing
instead; still do steps 1, 3, 6 and 7, because a restore must be rehearsed
either way, and the encrypted file is then kept on the server for the
hosting company's backup to pick up.

---

## Step 1. Make the backup passphrase

On the dashboard server. This is the key that locks every backup. **Without
it, no backup can ever be opened.**

```bash
sudo sh -c 'umask 077; openssl rand -hex 32 > /root/sqf-backup-passphrase'
```

**Check it worked:**

```bash
sudo stat -c '%a %U %s' /root/sqf-backup-passphrase
```

Prints `600 root 65`. Now copy it to `<PASSWORD_MANAGER>` (guide 4, #9),
without showing it. **(laptop)**

```bash
ssh <SSH_USER>@<SERVER_IP> "sudo cat /root/sqf-backup-passphrase" | tr -d '\n' | pbcopy
```

Paste it into the password manager, then clear the clipboard
(`pbcopy < /dev/null`).

## Step 2. Connect the backup destination (options B, C, D)

```bash
sudo apt-get install -y rclone
```

```bash
sudo rclone config
```

Choose `n` (new remote), name it `offsite`, pick the storage type you chose,
and type the login details it asks for (from the provider). Then make the
folder; `<BACKUP_REMOTE>` is `offsite:` followed by a bucket or folder name,
for example `offsite:sqf-backups`:

```bash
sudo rclone mkdir <BACKUP_REMOTE>
```

**Check it worked:**

```bash
sudo rclone lsd offsite: && echo test | sudo rclone rcat <BACKUP_REMOTE>/connection-test.txt && sudo rclone ls <BACKUP_REMOTE> && sudo rclone deletefile <BACKUP_REMOTE>/connection-test.txt
```

Lists the folder and shows `connection-test.txt` before deleting it.

## Step 3. Create the backup script

```bash
sudo tee /usr/local/bin/sqf-backup > /dev/null <<'EOF'
#!/bin/sh
# Daily dashboard backup: database, all files, site settings and .env,
# packed into one encrypted file and sent off the server.
# docs/runbooks/07-backups.md
set -eu
STACK=/opt/recruitment/local-frappe
REMOTE="${SQF_BACKUP_REMOTE:-}"        # empty = keep on the server only (option A)
LOCAL_KEEP=/var/backups/sqf
STAMP="$(date +%Y%m%d-%H%M)"
cd "$STACK"
SITE="$(grep '^FRAPPE_SITE_NAME=' .env | cut -d= -f2-)"
WORK="$(mktemp -d /var/tmp/sqf-backup.XXXXXX)"
trap 'rm -rf "$WORK"; docker compose exec -T backend rm -rf "/tmp/sqf-backup-$STAMP" >/dev/null 2>&1 || true' EXIT

docker compose exec -T backend bench --site "$SITE" backup --with-files --backup-path "/tmp/sqf-backup-$STAMP"
docker compose cp "backend:/tmp/sqf-backup-$STAMP" "$WORK/site"
cp .env "$WORK/stack.env"

umask 077
mkdir -p "$LOCAL_KEEP"
OUT="$LOCAL_KEEP/sqf-backup-$STAMP.tar.gpg"
tar -C "$WORK" -cf - site stack.env | gpg --batch --yes --pinentry-mode loopback \
  --passphrase-file /root/sqf-backup-passphrase --symmetric --cipher-algo AES256 -o "$OUT"

if [ -n "$REMOTE" ]; then
  rclone copy "$OUT" "$REMOTE/"
  rclone delete --min-age 30d "$REMOTE/"
  # Keep only the last 2 copies on the server when an off-server copy exists.
  ls -1t "$LOCAL_KEEP"/sqf-backup-*.tar.gpg | tail -n +3 | xargs -r rm -f
else
  find "$LOCAL_KEEP" -name 'sqf-backup-*.tar.gpg' -mtime +30 -delete
fi
echo "Backup OK: $(basename "$OUT") ($(du -h "$OUT" | cut -f1))"
EOF
```

```bash
sudo chmod 700 /usr/local/bin/sqf-backup
```

Run it once by hand (replace `<BACKUP_REMOTE>`; for option A leave the
`SQF_BACKUP_REMOTE=...` part out):

```bash
sudo SQF_BACKUP_REMOTE=<BACKUP_REMOTE> /usr/local/bin/sqf-backup
```

**Check it worked:** the last line is `Backup OK: sqf-backup-<date>.tar.gpg (<size>)`.
Then:

```bash
sudo rclone ls <BACKUP_REMOTE>
```

Shows the same file name. Nothing in the file is readable without the
passphrase:

```bash
sudo sh -c 'head -c 200 /var/backups/sqf/sqf-backup-*.tar.gpg | strings | head'
```

Shows no readable names, emails or text from the dashboard.

## Step 4. Run it every day

```bash
echo '30 1 * * * root SQF_BACKUP_REMOTE=<BACKUP_REMOTE> /usr/local/bin/sqf-backup >> /var/log/sqf-backup.log 2>&1' | sudo tee /etc/cron.d/sqf-backup > /dev/null
```

This runs at 01:30 server time every night.

**Check it worked:** the next morning:

```bash
sudo tail -n 3 /var/log/sqf-backup.log && sudo rclone ls <BACKUP_REMOTE>
```

Shows a new `Backup OK` line with today's date and the new file in the
destination.

## Step 5. Check the 30-day limit

The script deletes copies older than 30 days from the destination every
night. After the first month:

```bash
sudo rclone lsl <BACKUP_REMOTE> | sort -k2 | head -n 3
```

**Check it worked:** the oldest copy is not older than 30 days.

## Step 6. Restore rehearsal (before go-live, fake data only)

This proves a backup can really be brought back. Do it on the production
server **before** any real applicant data exists, so nothing real can be
lost. It is the same procedure as a real recovery.

1. Make a note of what is there now: in the HR screen, how many
   applications are in **All**, and one reference number with a document.
2. Run a backup (step 3, the hand-run command). Note the file name.
3. Make a visible change: submit one more fake application through the form
   (guide 3, step 9), and see it arrive.
4. Restore the backup from point 2 (commands below).
5. The fake application from point 3 is gone; everything from point 1 is
   back, and its document opens.

Commands for point 4. Set the file name first:

```bash
cd /opt/recruitment/local-frappe && export FRAPPE_SITE_NAME="$(grep '^FRAPPE_SITE_NAME=' .env | cut -d= -f2-)"; F=/var/backups/sqf/<file name from point 2>
```

Unpack it into a private folder (to restore from the destination instead,
first run `sudo rclone copy <BACKUP_REMOTE>/<file name> /var/backups/sqf/`):

```bash
R="$(sudo mktemp -d /var/tmp/sqf-restore.XXXXXX)" && sudo gpg --batch --pinentry-mode loopback --passphrase-file /root/sqf-backup-passphrase -d "$F" | sudo tar -C "$R" -xf - && sudo ls "$R/site"
```

**Check it worked:** lists files ending in `-database.sql.gz`, `-files.tar`,
`-private-files.tar` and `-site_config_backup.json`.

Stop the background workers, so nothing runs during the restore:

```bash
docker compose stop scheduler queue-short queue-long
```

Copy the backup into the app container and restore it. The database root
password is read from `.env` and not shown:

```bash
docker compose cp "$R/site" backend:/tmp/restore && docker compose exec -T -u root backend chown -R frappe /tmp/restore
```

```bash
DB_ROOT_PASSWORD="$(grep '^DB_ROOT_PASSWORD=' .env | cut -d= -f2-)" docker compose exec -T -e DB_ROOT_PASSWORD -e FRAPPE_SITE_NAME backend bash -c 'cd /tmp/restore && bench --site "$FRAPPE_SITE_NAME" restore *-database.sql.gz --with-public-files *-files.tar --with-private-files *-private-files.tar --db-root-password "$DB_ROOT_PASSWORD"'
```

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" migrate && docker compose start scheduler queue-short queue-long
```

Clean up:

```bash
docker compose exec -T backend rm -rf /tmp/restore && sudo rm -rf "$R"
```

**Check it worked:** point 5 above. Also the lock-out check from guide 1,
step 12 still prints `4`, and a test email (guide 6, step 4) still arrives
(the stored mailbox password survived). Write the date and result in
`docs/go_no_go.md` (backups gate).

TODO(verify) on the rehearsal: `bench restore` keeps the site's current
encryption key. On the same server it is the same key, so it just works. On
a brand-new server (a full rebuild after losing the server), put the
`encryption_key` from `-site_config_backup.json` into the new site's
`site_config.json` before the restore, or re-enter the mailbox password with
guide 6, step 3 after it.

## Restoring after a real problem

Same as step 6, points 4 and 5, using the newest good backup. On a new
server, do guide 1 first (with the `.env` values from `stack.env` inside the
backup, so the secrets stay the same), then the restore. Tell HR which day the
data goes back to: any work done after that backup must be done again.
Applications delivered after that backup are not in the restored dashboard,
and the website cannot resend them (it deletes its copy once the dashboard
confirms delivery). Applications still waiting on the website are sent as
normal.
