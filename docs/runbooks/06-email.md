# 6. Email

The dashboard sends sign-in codes, applicant emails and interview
invitations through the company's own mail server.

**Facts (2026-12-10)**

| | |
|---|---|
| Mail server | The company's hosted mail server (cPanel). **Not** Microsoft 365 |
| SMTP server | `mail.seqfast.com` |
| Port | `465`, SSL |
| Login | Plain username and password (Frappe "Basic" login) |
| Sender | `careers@seqfast.com` (being created), shown as "Sequoia HR" |
| Limit | 500 emails a day |
| Test from this server | Reached Gmail inbox. DKIM and DMARC pass. SPF "soft fail" until the SPF record is fixed (step 2) |

The website's own emails (the failed-delivery alert, guide 8) are sent by
WordPress on the website server, not by the dashboard.

**Before you start**

- Guide 1 is done, including step 15 (port 465 open from the app).
- The mail administrator has created `careers@seqfast.com` and its password
  is in `<PASSWORD_MANAGER>` (guide 4, #7).

---

## Step 1. Check the mailbox works

Sign in to the mailbox once in the cPanel webmail with its password.

**Check it worked:** the inbox opens. This proves the address and password
are right before the dashboard uses them.

## Step 2. Fix the SPF record (mail administrator)

SPF tells other mail servers which servers may send for seqfast.com. Today
it soft-fails for this mail server. The administrator adds
`include:eig.spf.a.cloudfilter.net` to the **existing** SPF record of
seqfast.com (where the DNS is managed, see guide 2, step 1).

There must be only one SPF record (one TXT record starting with `v=spf1`).
Add the new part to it, before its last part (`~all` or `-all`). Do not
create a second one.

**Check it worked (laptop):**

```bash
dig +short TXT seqfast.com | grep -i 'v=spf1'
```

Shows exactly one line, and it contains `include:eig.spf.a.cloudfilter.net`.

## Step 3. Create the sending account in the dashboard

Done from the server, because nobody can sign in yet (sign-in itself needs
email). The mailbox password is typed at a hidden prompt: it is not shown,
not saved in the command history, and the dashboard stores it encrypted.

On the dashboard server:

```bash
cd /opt/recruitment/local-frappe && export FRAPPE_SITE_NAME="$(grep '^FRAPPE_SITE_NAME=' .env | cut -d= -f2-)"
```

```bash
read -r -s -p "Password of careers@seqfast.com: " SMTP_PASSWORD; echo; export SMTP_PASSWORD
```

```bash
docker compose exec -T -e FRAPPE_SITE_NAME -e SMTP_PASSWORD backend env/bin/python - <<'EOF'
import os
os.chdir("/home/frappe/frappe-bench/sites")
import frappe

frappe.init(site=os.environ["FRAPPE_SITE_NAME"], sites_path=".")
frappe.connect()
try:
    values = {
        "email_account_name": "Sequoia HR",
        "email_id": "careers@seqfast.com",
        "auth_method": "Basic",
        "password": os.environ["SMTP_PASSWORD"],
        "enable_incoming": 0,
        "enable_outgoing": 1,
        "default_outgoing": 1,
        "smtp_server": "mail.seqfast.com",
        "smtp_port": "465",
        "use_tls": 0,
        "use_ssl_for_outgoing": 1,
        "no_smtp_authentication": 0,
        "always_use_account_email_id_as_sender": 1,
        "always_use_account_name_as_sender_name": 1,
        "send_unsubscribe_message": 0,
        "track_email_status": 0,
        "add_signature": 0,
    }
    name = frappe.db.get_value("Email Account", {"email_id": values["email_id"]}, "name")
    doc = frappe.get_doc("Email Account", name) if name else frappe.new_doc("Email Account")
    doc.update(values)
    doc.save(ignore_permissions=True)
    for other in frappe.get_all("Email Account", filters={"name": ["!=", doc.name], "default_outgoing": 1}, pluck="name"):
        frappe.db.set_value("Email Account", other, "default_outgoing", 0)
    frappe.db.commit()
    print("Sending account saved: Sequoia HR <careers@seqfast.com>")
finally:
    frappe.destroy()
EOF
```

```bash
unset SMTP_PASSWORD
```

**Check it worked:** prints `Sending account saved: Sequoia HR <careers@seqfast.com>`.
If it stops with a login or connection error, the password or port 465 is
wrong: check step 1 and guide 1, step 15, then run the three commands again.

The settings are the same as the tested laptop setup, except the server,
port, SSL and login. TODO(verify) on staging: Frappe checks the login when
the account is saved; confirm it does so on this server.

## Step 4. Send a test email

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" execute frappe.sendmail --kwargs "{'recipients': ['<TEST_EMAIL>'], 'subject': 'Test from the HR dashboard', 'message': 'This is a test. Please ignore.', 'now': True}"
```

**Check it worked:** `<TEST_EMAIL>` gets the message within a minute, from
"Sequoia HR" `<careers@seqfast.com>`, in the inbox (not spam). In Gmail,
open it, choose **Show original**, and check SPF, DKIM and DMARC all say
`PASS` (SPF only after step 2).

## Step 5. Give the Administrator a real address for sign-in codes

The Administrator needs the 6-digit code too. Until now it has no real
address.

```bash
read -r -p "Mailbox for the Administrator's sign-in codes: " ADMIN_EMAIL; export ADMIN_EMAIL
```

```bash
docker compose exec -T -e FRAPPE_SITE_NAME -e ADMIN_EMAIL backend env/bin/python - <<'EOF'
import os
os.chdir("/home/frappe/frappe-bench/sites")
import frappe

frappe.init(site=os.environ["FRAPPE_SITE_NAME"], sites_path=".")
frappe.connect()
try:
    frappe.db.set_value("User", "Administrator", "email", os.environ["ADMIN_EMAIL"].strip().lower())
    frappe.db.commit()
    print("Administrator codes go to the new address.")
finally:
    frappe.destroy()
EOF
```

```bash
unset ADMIN_EMAIL
```

**Check it worked:** go to `https://<DASHBOARD_HOST>/login`, sign in as
`Administrator` with `FRAPPE_ADMIN_PASSWORD` (guide 4). A code arrives at
`<ADMIN_EMAIL>` from "Sequoia HR". After the code, Desk opens.

## Step 6. Check the HR contact address

Applicant emails say "please do not reply" and give the HR contact address.
It was set in guide 1, step 6 (`HIRING_CONTACT_EMAIL`).

```bash
grep '^HIRING_CONTACT_EMAIL=' .env
```

**Check it worked:** shows `<HR_CONTACT_EMAIL>`, not `hr@example.test`.

To change it later:

```bash
sed -i 's/^HIRING_CONTACT_EMAIL=.*/HIRING_CONTACT_EMAIL=<HR_CONTACT_EMAIL>/' .env && docker compose up -d --wait
```

## Step 7. Check the first real applicant-style email

Done in guide 3, step 9 (the fake test application). The "Application
received" email reaches `<TEST_EMAIL>`, from "Sequoia HR", with the post, the
reference number and the HR contact address, and no personal details.

**Check it worked:** as described. Also check it is not in spam.

## The 500-a-day limit

Each sign-in sends one code. Each application sends one "received" email.
Each interview sends one email per panel member, plus reminders and HR
notices. For 3 HR staff this is far below 500 on a normal day. Guide 8 shows
how to count today's emails. If the limit is reached, the mail server
refuses more until the next day, and sign-in codes stop arriving too.
