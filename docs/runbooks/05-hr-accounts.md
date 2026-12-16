# 5. Real HR accounts and roles

Creates the HR staff accounts on the dashboard and gives each one its role.

**Rules**

- Real names and email addresses are typed **only on the dashboard server**,
  at the prompts below. Never in git, tests, screenshots, reports or chat
  logs. This guide uses job titles only.
- Nobody else ever knows a person's password. Each person sets their own
  from an email link.
- HR staff use the HR screen at `https://<DASHBOARD_HOST>/hiring`. They
  never use Desk.

**Before you start:** guides 1, 2 and 6 are done (each new person gets a
"set your password" email, and every sign-in needs a code by email).

---

## The four roles (as built)

The screen shows the short name; the system uses the long name.

| Role on screen | System name | Who (decided in phase 4) |
|---|---|---|
| HR Admin | `Hiring Admin` | HR |
| Director | `Hiring Admin` + `Hiring Director` | The Boss (decided 2026-12-16) |
| HR Manager | `Hiring Manager` | The admin manager |
| Interviewer | `Hiring Interviewer` | A separate interview-taker account (person not named yet) |
| Auditor | `Hiring Auditor` | Nobody yet |

What each role can do is in `docs/design.md`, section "Roles". In short:
HR Admin can do everything on the HR screen, including Settings, undoing a
rejection and deleting on request. A Director is an HR Admin shown as
"Director": exactly the same powers and the same emails (including the
interview notices to every HR Admin). `Hiring Director` on its own gives no
access; it only changes the label, so a Director always has both roles. HR Manager can do the daily work but not
those three. Interviewer only sees their own interviews. Auditor can look but
not change anything, and never sees personal details or salary.

Give each person exactly one role (a Director: the two roles above).

---

## Step 1. Go to the dashboard folder

On the dashboard server:

```bash
cd /opt/recruitment/local-frappe && export FRAPPE_SITE_NAME="$(grep '^FRAPPE_SITE_NAME=' .env | cut -d= -f2-)"
```

**Check it worked:**

```bash
echo "$FRAPPE_SITE_NAME"
```

Prints `<DASHBOARD_HOST>`.

## Step 2. Create one account

Run these two commands once per person. The first asks for the person's
details; type them at the prompts (they are not saved in the command
history). The second creates the account and sends the "set your password"
email.

```bash
read -r -p "Work email: " HR_EMAIL; read -r -p "First name: " HR_FIRST; read -r -p "Last name: " HR_LAST; read -r -p "Role (Hiring Admin, Director, Hiring Manager, Hiring Interviewer or Hiring Auditor): " HR_ROLE; export HR_EMAIL HR_FIRST HR_LAST HR_ROLE
```

```bash
docker compose exec -T -e FRAPPE_SITE_NAME -e HR_EMAIL -e HR_FIRST -e HR_LAST -e HR_ROLE backend env/bin/python - <<'EOF'
import os
os.chdir("/home/frappe/frappe-bench/sites")
import frappe

ROLES = {"Hiring Admin": ["Hiring Admin"], "Director": ["Hiring Admin", "Hiring Director"],
         "Hiring Manager": ["Hiring Manager"], "Hiring Interviewer": ["Hiring Interviewer"],
         "Hiring Auditor": ["Hiring Auditor"]}
frappe.init(site=os.environ["FRAPPE_SITE_NAME"], sites_path=".")
frappe.connect()
try:
    role = os.environ["HR_ROLE"].strip()
    email = os.environ["HR_EMAIL"].strip().lower()
    if role not in ROLES:
        raise SystemExit("Stopped: the role must be one of " + ", ".join(ROLES))
    wanted = ROLES[role]
    if frappe.db.exists("User", email):
        raise SystemExit("Stopped: an account with this email already exists")
    user = frappe.new_doc("User")
    user.email = email
    user.first_name = os.environ["HR_FIRST"].strip()
    user.last_name = os.environ["HR_LAST"].strip()
    user.enabled = 1
    user.send_welcome_email = 0
    user.flags.no_welcome_mail = True
    user.set("roles", [{"role": r} for r in wanted])
    user.insert()
    user.reload()
    if user.user_type != "Website User" or {r.role for r in user.roles} != set(wanted):
        frappe.db.rollback()
        raise SystemExit("Stopped: the account did not come out as an HR-screen-only account; ask a developer")
    frappe.db.commit()
    user._reset_password(send_email=True)  # Frappe 15: the method is _reset_password
    frappe.db.commit()
    print("Created, with one role. A 'set your password' email was sent.")
finally:
    frappe.destroy()
EOF
```

```bash
unset HR_EMAIL HR_FIRST HR_LAST HR_ROLE
```

**Check it worked:** the last line says
`Created, with one role. A 'set your password' email was sent.`
Within a few minutes the person gets a password email from Sequoia HR.

TODO(verify) on staging: the "set your password" email arrives and its link
opens the password page (`/update-password`, which HR accounts are allowed
to reach).

## Step 3. The person signs in for the first time

Tell the person (in person or by phone, not in a shared document):

1. Open the email "Password Reset" (from Sequoia HR) and choose a password.
2. Go to `https://<DASHBOARD_HOST>/login`, type email and password.
3. Type the 6-digit code that arrives by email (valid 5 minutes, once).

If they lose the email, they can use **Forgot password?** on the sign-in
page (at most 3 times an hour).

**Always use the newest "Password Reset" email.** Each new one cancels the
link in the one before, and an old link shows "Invalid Link". Gmail puts
these emails in one conversation (same subject), so when several accounts
use one mailbox (for example `name+admin@` and `name+manager@` while
testing), check the "to" line of the message before clicking.

**Check it worked:** they land on the HR screen and see only their role's
menu (HR Admin: Home, Applications, Interviews, Audit log, Settings). An HR
Admin can see everyone under **Settings > HR team**, each with their role,
shown as active, and with the email code required.

Do steps 2 and 3 for each person. Start with the HR Admin, so the HR Admin
can check the others under **Settings > HR team**.

## Step 4. When someone leaves: disable the account

Disabling keeps the person's name on the history and audit log (nothing is
lost), but they can no longer sign in.

```bash
read -r -p "Work email of the leaver: " HR_EMAIL; export HR_EMAIL
```

```bash
docker compose exec -T -e FRAPPE_SITE_NAME -e HR_EMAIL backend env/bin/python - <<'EOF'
import os
os.chdir("/home/frappe/frappe-bench/sites")
import frappe
from frappe.sessions import clear_sessions

frappe.init(site=os.environ["FRAPPE_SITE_NAME"], sites_path=".")
frappe.connect()
try:
    email = os.environ["HR_EMAIL"].strip().lower()
    if not frappe.db.exists("User", email):
        raise SystemExit("Stopped: no account with this email")
    frappe.db.set_value("User", email, "enabled", 0)
    clear_sessions(user=email, force=True)
    frappe.db.commit()
    print("Disabled and signed out.")
finally:
    frappe.destroy()
EOF
```

```bash
unset HR_EMAIL
```

**Check it worked:** prints `Disabled and signed out.` The person can no
longer sign in, and **Settings > HR team** shows them as not active.

## Step 5. Change someone's role

Nothing needs to be disabled. As Administrator in Desk
(`https://<DASHBOARD_HOST>/app/user`), open the person, remove the old role
and tick the new one under **Roles**, and save. Keep exactly one of the four
Hiring roles, and no other role. For a Director, tick both `Hiring Admin` and
`Hiring Director`.

**Check it worked:** after signing in again, the person sees the new role's
menu.

## The Administrator account

Not an HR account. It is the only account that may use Desk. Its password is
`FRAPPE_ADMIN_PASSWORD` (guide 4) and its sign-in code goes to
`<ADMIN_EMAIL>` (guide 6, step 5). Use it only for the steps in these guides.
