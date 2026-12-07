"""Audit log (phase 3, checkpoint 7): who did what, when, from which address.

One read-only list built from two records that already exist:
  - Hiring Event: everything done to an application (stage changes, reveals,
    documents, notes, interviews, emails). Shown with the reference number
    only, never the applicant's name (decision 2026-12-03).
  - Frappe's Activity Log: sign-ins, sign-outs and failed sign-ins
    (frappe/auth.py add_authentication_log). A lock-out is not recorded by
    Frappe, so record_lockout() below adds one entry per lock.

Neither record can be changed or deleted from the HR screen: Hiring Event has
no permissions at all, HR roles have no Desk access, and the request guard
allows only our own methods (hiring/guard.py). Frappe keeps its Activity Log
for 2 years (hiring/setup.py AUDIT_DAYS); Hiring Event is never cleared.
"""

import frappe
from frappe.utils import cint

from recruitment_dashboard.hiring import rules
from recruitment_dashboard.hiring.applicants import _full_names, _iso

LOCKED_TEXT = "has been locked"
LOCK_SUBJECT = "Account locked"

# Activity Log rows as audit actions. Frappe's failure messages are fixed
# strings (frappe/auth.py), never what the person typed.
ACTIVITY_SQL = f"""
    select a.creation as at, a.user as user,
        case
            when a.operation = 'Logout' then 'Signed out'
            when a.status = 'Success' then 'Signed in'
            when a.subject = '{LOCK_SUBJECT}' then 'Account locked'
            else 'Sign-in failed'
        end as action,
        null as reference, null as from_stage, null as to_stage,
        case
            when a.status = 'Success' then null
            when a.subject = '{LOCK_SUBJECT}' then 'Too many wrong tries: locked for 10 minutes'
            when a.subject like '%%Verification code%%' then 'Wrong or expired email code'
            when a.subject like 'API key%%' then 'Wrong API key'
            when a.subject like 'User disabled%%' then 'Account switched off'
            else 'Wrong email or password'
        end as detail,
        a.ip_address as ip
    from `tabActivity Log` a
    where a.operation in ('Login', 'Logout')
"""

EVENT_SQL = """
    select e.creation as at, e.user as user, e.event as action,
        coalesce(ja.reference_number, e.reference_number) as reference,
        e.from_stage, e.to_stage, e.detail, e.ip_address as ip
    from `tabHiring Event` e
    left join `tabJob Applicant` ja on ja.name = e.applicant
"""


def people():
    """Who the filter offers: everyone with an HR role, plus Administrator."""
    users = frappe.db.sql(
        """select distinct u.name, u.full_name from `tabUser` u
           join `tabHas Role` r on r.parent = u.name and r.parenttype = 'User'
           where r.role in %(roles)s order by u.full_name""",
        {"roles": tuple(rules.HIRING_ROLES)},
        as_dict=True,
    )
    return [{"user": u.name, "name": u.full_name or u.name} for u in users] + [
        {"user": "Administrator", "name": "Administrator"}]


def list_audit(args):
    """One page of the audit log, newest first."""
    where, values = [], {}
    if args["who"]:
        where.append("t.user = %(who)s")
        values["who"] = args["who"]
    if args["kind"]:
        where.append("t.action in %(actions)s")
        values["actions"] = tuple(rules.AUDIT_KINDS[args["kind"]])
    if args["reference"]:
        where.append("t.reference = %(reference)s")
        values["reference"] = args["reference"]
    if args["date_from"]:
        where.append("t.at >= %(date_from)s")
        values["date_from"] = args["date_from"]
    if args["date_to"]:
        where.append("t.at < date_add(%(date_to)s, interval 1 day)")
        values["date_to"] = args["date_to"]
    clause = ("where " + " and ".join(where)) if where else ""
    union = f"({EVENT_SQL} union all {ACTIVITY_SQL}) t"

    total = cint(frappe.db.sql(f"select count(*) from {union} {clause}", values)[0][0])
    size = rules.AUDIT_PAGE_SIZE
    page_count = max(1, -(-total // size))
    page = min(args["page"], page_count)
    rows = frappe.db.sql(
        f"""select t.* from {union} {clause}
            order by t.at desc limit %(limit)s offset %(offset)s""",
        dict(values, limit=size, offset=(page - 1) * size),
        as_dict=True,
    )

    known = set(frappe.get_all("User", filters={"name": ["in", list({r.user for r in rows if r.user}) or [""]]},
                               pluck="name"))
    names = _full_names([r.user for r in rows if r.user in known])
    out = []
    for r in rows:
        if r.user == "Administrator":
            who = "Administrator"
        elif not r.user and r.action == "Application deleted":
            who = "Automatic clean-out"  # The nightly job (checkpoint 8).
        elif r.user in known:
            who = names.get(r.user)
        else:
            # A failed sign-in for an address that has no account: never echo what was typed.
            who = "Unknown account"
        out.append({
            "at": _iso(r.at), "who": who, "action": r.action, "reference": r.reference,
            "from_stage": r.from_stage, "to_stage": r.to_stage, "detail": r.detail, "ip": r.ip,
        })
    return {
        "rows": out, "total": total, "page": page, "page_count": page_count, "page_size": size,
        "people": people(),
        "kinds": [{"key": k, "label": rules.AUDIT_KIND_LABELS[k]} for k in rules.AUDIT_KINDS],
    }


def record_lockout(response=None, request=None):
    """after_request hook: write "Account locked" when Frappe refuses a sign-in
    because of too many wrong tries (frappe/auth.py get_login_attempt_tracker
    throws without recording anything). Once per account per lock period."""
    if response is None or request is None or request.path != "/api/method/login":
        return
    if response.status_code < 400 or LOCKED_TEXT not in response.get_data(as_text=True):
        return
    # Frappe throws SecurityException, which has no HTTP code, so the reply is
    # a 500 "server error" and the sign-in page says "Something went wrong".
    # 429 is the right code, and the page then says "Too many requests"
    # (review 2026-12-07).
    response.status_code = 429
    user = (request.form.get("usr") or "").strip()
    tmp_id = request.form.get("tmp_id")
    if not user and tmp_id:
        user = frappe.cache.get_value(f"{tmp_id}_usr") or ""
    user = frappe.db.get_value("User", {"name": user}, "name") or frappe.db.get_value(
        "User", {"email": user}, "name") if user else None
    key = f"hiring-lock-logged:{user or 'unknown:' + (frappe.local.request_ip or '')}"
    if frappe.cache.get_value(key, expires=True):
        return
    lock = cint(frappe.db.get_single_value("System Settings", "allow_login_after_fail")) or 60
    frappe.cache.set_value(key, 1, expires_in_sec=lock)
    frappe.get_doc({"doctype": "Activity Log", "user": user or "Unknown User", "status": "Failed",
                    "subject": LOCK_SUBJECT, "operation": "Login"}).insert(ignore_permissions=True, ignore_links=True)
    frappe.db.commit()
