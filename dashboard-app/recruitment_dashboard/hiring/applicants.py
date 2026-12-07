"""Reading applications for the HR screen (list and applicant page).

Not whitelisted: hiring/api.py checks the caller's role and calls these.
Every reply is built field by field from the role's allowed sections
(hiring/rules.py), so data a role may not see is never sent.

Applicants are always identified by their SQF reference, never by the
record's internal name (older test records used the email as their name).
Records without an SQF reference did not come through the form and are not
shown on the HR screen.
"""

from datetime import timedelta

import os

import frappe
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime

from recruitment_dashboard.hiring import rules

DOCTYPE = "Job Applicant"
# Only applications that came through the form (SQF reference). No "%" here:
# frappe.db.sql formats queries with values, so a literal "%" would need escaping.
FROM_FORM = "left(ja.reference_number, 4) = 'SQF-'"
STAGE_SQL = "coalesce(nullif(ja.hr_stage, ''), 'New')"
APPLIED_SQL = "coalesce(ja.received_at, ja.creation)"
EXPERIENCE_SQL = "coalesce(ja.total_experience_months, 0)"


def _has_level(level):
    return (
        "exists (select 1 from `tabApplicant Qualification` q"
        " where q.parenttype = 'Job Applicant' and q.parent = ja.name"
        f" and q.level = '{level}')"
    )


CTET_SQL = _has_level("ctet")
BED_SQL = _has_level("bed")
JOB_TITLE_SQL = "coalesce(jo.job_title, ja.designation, ja.job_title)"

SORT_SQL = {
    "applied_at": APPLIED_SQL,
    "applicant_name": "ja.applicant_name",
    "reference": "ja.reference_number",
    "job_title": JOB_TITLE_SQL,
    "stage": STAGE_SQL,
    "experience_months": EXPERIENCE_SQL,
}

LEVEL_LABELS = {
    "class_x": "Class X",
    "class_xii": "Class XII",
    "graduation": "Graduation",
    "post_graduation": "Post graduation",
    "bed": "B.Ed.",
    "ctet": "CTET",
    "additional": "Additional",
}
LEVEL_ORDER = tuple(LEVEL_LABELS)

# Form category keys -> labels on the careers site.
CATEGORY_LABELS = {"academic": "Academics", "sports": "Sports", "operations": "Operations", "technology": "Technology"}

def _like(text):
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _iso(value):
    return get_datetime(value).isoformat(timespec="minutes") if value else None


def _week_start(today):
    return today - timedelta(days=today.weekday())


def _where(args, with_stage=True):
    """SQL conditions and values for the list filters (args already validated)."""
    conditions = [FROM_FORM]
    values = {}
    if with_stage:
        if args["stage"] == "active":
            conditions.append(f"{STAGE_SQL} in %(active)s")
            values["active"] = rules.ACTIVE_STAGES
        elif args["stage"] != "all":
            conditions.append(f"{STAGE_SQL} = %(stage)s")
            values["stage"] = args["stage"]
    if args["q"]:
        conditions.append("(ja.applicant_name like %(q)s or ja.reference_number like %(q)s)")
        values["q"] = _like(args["q"])
    if args["job"]:
        conditions.append("ja.job_title = %(job)s")
        values["job"] = args["job"]
    teaching = {"ctet": f"{CTET_SQL} and not {BED_SQL}", "bed": f"{BED_SQL} and not {CTET_SQL}",
                "both": f"{CTET_SQL} and {BED_SQL}"}.get(args["teaching"])
    if teaching:
        conditions.append(f"({teaching})")
    talent = "coalesce(ja.talent_pool_consent, 0) = 1"
    if args["talent"] == "yes":
        conditions.append(talent)
    elif args["talent"] == "no":
        conditions.append(f"not {talent}")
    if args["exp_min"] is not None:
        conditions.append(f"{EXPERIENCE_SQL} >= %(exp_min)s")
        values["exp_min"] = args["exp_min"] * 12
    if args["exp_max"] is not None:
        conditions.append(f"{EXPERIENCE_SQL} < %(exp_max)s")
        values["exp_max"] = (args["exp_max"] + 1) * 12  # "up to 10 years" includes 10 y 11 m
    if args["applied"]:
        today = getdate(now_datetime())
        start = {"today": today, "week": _week_start(today), "30days": add_days(today, -29)}[args["applied"]]
        conditions.append(f"date({APPLIED_SQL}) >= %(applied_from)s")
        values["applied_from"] = start
    return " and ".join(conditions), values


JOINS = "from `tabJob Applicant` ja left join `tabJob Opening` jo on jo.name = ja.job_title"


def list_applications(args):
    where, values = _where(args)
    total = int(frappe.db.sql(f"select count(*) {JOINS} where {where}", values)[0][0])

    page_count = max(1, -(-total // rules.PAGE_SIZE))
    page = min(args["page"], page_count)
    order = "asc" if args["order"] == "asc" else "desc"
    sort_sql = SORT_SQL[rules.LIST_SORTS[args["sort"]]]
    values = dict(values, limit=rules.PAGE_SIZE, offset=(page - 1) * rules.PAGE_SIZE)
    rows = frappe.db.sql(
        f"""select ja.name, ja.reference_number, ja.applicant_name, {JOB_TITLE_SQL} as job_title,
                   {STAGE_SQL} as stage, {EXPERIENCE_SQL} as experience_months, ja.is_fresher,
                   {CTET_SQL} as ctet, {BED_SQL} as bed, {APPLIED_SQL} as applied_at
            {JOINS} where {where}
            order by {sort_sql} {order}, ja.reference_number {order}
            limit %(limit)s offset %(offset)s""",
        values,
        as_dict=True,
    )

    names = [row.name for row in rows]
    quals = {}
    if names:
        for parent, level, qualification in frappe.db.sql(
            """select parent, level, qualification from `tabApplicant Qualification`
               where parenttype = 'Job Applicant' and parent in %(names)s order by idx""",
            {"names": tuple(names)},
        ):
            quals.setdefault(parent, []).append((level, qualification))

    # Tab counts: same filters, any stage.
    where_any, values_any = _where(args, with_stage=False)
    by_stage = dict.fromkeys(rules.STAGES, 0)
    for stage, count in frappe.db.sql(
        f"select {STAGE_SQL} as stage, count(*) {JOINS} where {where_any} group by stage", values_any
    ):
        if stage in by_stage:
            by_stage[stage] = int(count)
    tabs = {"active": sum(by_stage[s] for s in rules.ACTIVE_STAGES), "all": sum(by_stage.values())}
    tabs.update(by_stage)

    jobs = [
        {"job_id": job_id, "title": title}
        for job_id, title in frappe.db.sql(
            f"""select ja.job_title, {JOB_TITLE_SQL} as title {JOINS}
                where {FROM_FORM} and ifnull(ja.job_title, '') != ''
                group by ja.job_title, title order by title"""
        )
    ]

    return {
        "rows": [
            {
                "reference": row.reference_number,
                "applicant_name": row.applicant_name,
                "job_title": row.job_title,
                "stage": row.stage,
                "experience_months": cint(row.experience_months),
                "is_fresher": bool(row.is_fresher),
                "ctet": bool(row.ctet),
                "bed": bool(row.bed),
                "highest_qualification": rules.highest_qualification(quals.get(row.name, [])),
                "applied_at": _iso(row.applied_at),
            }
            for row in rows
        ],
        "total": total,
        "page": page,
        "page_count": page_count,
        "page_size": rules.PAGE_SIZE,
        "tabs": tabs,
        "jobs": jobs,
        "filters": args,
    }


def neighbours(args, reference):
    """Where an applicant sits in the Applications list with these filters and
    this sort: position (1-based), total, and the references just before and
    after. Same conditions and order as list_applications, so Previous / Next
    walks exactly the list HR came from. Only references are returned."""
    where, values = _where(args)
    order = "asc" if args["order"] == "asc" else "desc"
    sort_sql = SORT_SQL[rules.LIST_SORTS[args["sort"]]]
    refs = [r[0] for r in frappe.db.sql(
        f"""select ja.reference_number {JOINS} where {where}
            order by {sort_sql} {order}, ja.reference_number {order}""",
        values,
    )]
    if reference not in refs:
        return {"position": None, "total": len(refs), "previous": None, "next": None}
    i = refs.index(reference)
    return {
        "position": i + 1,
        "total": len(refs),
        "previous": refs[i - 1] if i > 0 else None,
        "next": refs[i + 1] if i + 1 < len(refs) else None,
    }


def find_name(reference):
    """Internal record name for an SQF reference, or raise DoesNotExistError."""
    if not rules.is_reference(reference):
        raise frappe.DoesNotExistError("Application not found.")
    name = frappe.db.get_value(DOCTYPE, {"reference_number": reference}, "name")
    if not name:
        raise frappe.DoesNotExistError("Application not found.")
    return name


def _full_names(users):
    users = [u for u in set(users) if u]
    if not users:
        return {}
    names = dict(frappe.get_all("User", filters={"name": ["in", users]}, fields=["name", "full_name"], as_list=True))
    # The website's delivery account (ingest) acts for the system, not a person.
    system = {"Administrator", "Guest", os.environ.get("RECRUITMENT_INGEST_USER") or "Administrator"}
    names.update({u: "System" for u in users if u in system})
    return {u: names.get(u) or "Former user" for u in users}


def other_applications(name, email):
    """Other applications from the same email address (any post), newest first."""
    if not email:
        return []
    rows = frappe.db.sql(
        f"""select ja.reference_number, ja.job_title, jo.job_title as title, ja.designation, {STAGE_SQL} as stage,
                   {APPLIED_SQL} as applied
            {JOINS}
            where {FROM_FORM} and lower(ja.email_id) = lower(%(email)s) and ja.name != %(name)s
            order by applied desc limit 20""",
        {"email": email, "name": name},
        as_dict=True,
    )
    return [{"reference": r.reference_number, "job_title": r.title or r.designation or r.job_title,
             "stage": r.stage, "applied_at": _iso(r.applied)} for r in rows]


def applicant_view(name, roles):
    """The applicant page for these roles: only the sections they may see."""
    sections = rules.applicant_sections(roles)
    doc = frappe.get_doc(DOCTYPE, name)
    job = frappe.db.get_value("Job Opening", doc.job_title, ["job_title"], as_dict=True) if doc.job_title else None
    job_title = (job and job.job_title) or doc.designation or doc.job_title
    stage = doc.hr_stage or "New"

    last_move = frappe.get_all(
        "Hiring Event",
        filters={"applicant": name, "event": "Stage changed"},
        fields=["user", "creation"],
        order_by="creation desc",
        limit=1,
    )
    events = frappe.get_all(
        "Hiring Event",
        filters={"applicant": name},
        fields=["event", "from_stage", "to_stage", "detail", "user", "creation"],
        order_by="creation desc",
        limit=200,
    ) if "history" in sections else []
    notes = frappe.get_all(
        "Hiring Note",
        filters={"applicant": name},
        fields=["note", "owner", "creation"],
        order_by="creation desc",
        limit=200,
    ) if "notes" in sections else []
    who = _full_names([e.user for e in events] + [n.owner for n in notes] + [m.user for m in last_move])

    quals = sorted(
        doc.get("qualifications") or [],
        key=lambda q: (LEVEL_ORDER.index(q.level) if q.level in LEVEL_ORDER else 99, q.idx),
    )
    levels = {q.level for q in quals}

    view = {
        "reference": doc.reference_number,
        "applicant_name": doc.applicant_name,
        "job_title": job_title,
        "job_category": CATEGORY_LABELS.get(doc.get("job_category"), doc.get("job_category") or ""),
        "applied_at": _iso(doc.get("received_at") or doc.creation),
        "experience_months": cint(doc.get("total_experience_months")),
        "is_fresher": bool(doc.get("is_fresher")),
        "stage": stage,
        "stage_since": _iso(doc.get("hr_stage_since")),
        "stage_by": who.get(last_move[0].user) if last_move else None,
        "ctet": "ctet" in levels,
        "bed": "bed" in levels,
        "can_reveal": rules.has_any(roles, rules.REVEAL_ROLES),
        "can_add_note": rules.has_any(roles, rules.NOTE_WRITE_ROLES),
        "sections": sorted(sections),
    }
    if "candidate" in sections:
        view["also_applied"] = other_applications(name, doc.email_id)
        view["candidate"] = {
            "applicant_name": doc.applicant_name,
            "email": doc.email_id,
            "position": job_title,
            "category": CATEGORY_LABELS.get(doc.get("job_category"), doc.get("job_category") or ""),
            "talent_pool_consent": bool(doc.get("talent_pool_consent")),
        }
    if "personal" in sections:
        # Values only through reveal_personal (recorded); here just that it exists.
        view["personal"] = {"hidden": True}
    if "qualifications" in sections:
        view["qualifications"] = [
            {
                "level": LEVEL_LABELS.get(q.level, q.level),
                "qualification": q.qualification,
                "board": q.board_institute_university,
                "year": q.passing_year or None,
                "result": q.percentage_grade,
                "subjects": q.subjects,
            }
            for q in quals
        ]
    if "experience" in sections:
        view["experience"] = [
            {
                "designation": e.designation,
                "organization": e.organization,
                "post_held": e.post_held,
                "from_month": e.from_month,
                "to_month": None if e.current else e.to_month,
                "current": bool(e.current),
                "total_months": cint(e.total_months),
            }
            for e in doc.get("experiences") or []
        ]
    if "salary" in sections:
        view["salary"] = {
            "current_ctc_lpa": flt(doc.get("current_ctc_lpa")) or None,
            "expected_ctc_lpa": flt(doc.get("expected_ctc_lpa")) or None,
            "notice_period": doc.get("notice_period") or None,
        }
    if "documents" in sections:
        from recruitment_dashboard.hiring import documents

        rows = documents.document_rows(name)
        can_documents = rules.has_any(roles, rules.DOCUMENT_ROLES)
        for row in rows:
            # The Auditor sees which documents exist, never their content.
            row["can_open"] = bool(row["can_open"] and can_documents)
        view["documents"] = rows
        view["can_open_documents"] = can_documents
        if rules.has_any(roles, rules.RECORD_ROLES):
            view["records"] = documents.record_rows(name)
            view["can_regenerate"] = rules.has_any(roles, rules.REGENERATE_ROLES)
    if "declaration" in sections:
        view["declaration"] = {
            "version": doc.get("declaration_text_version"),
            "text": doc.get("declaration_text"),
            "accepted": bool(doc.get("declaration_accepted")),
            "typed_name": doc.get("declaration_typed_name"),
            "signature_provided": bool(doc.get("declaration_signature")),
            "signature_status": next((r["status"] for r in view.get("documents") or [] if r["slot"] == "signature"), None),
            "signature_can_open": next((r["can_open"] for r in view.get("documents") or [] if r["slot"] == "signature"), False),
            "submitted_at": _iso(doc.get("submitted_at")),
        }
    if "notes" in sections:
        view["notes"] = [
            {"note": n.note, "by": who.get(n.owner), "at": _iso(n.creation)} for n in notes
        ]
    if "history" in sections:
        history = [
            {"event": e.event, "from_stage": e.from_stage, "to_stage": e.to_stage,
             "detail": e.detail, "by": who.get(e.user), "at": _iso(e.creation)}
            for e in events
        ]
        history.append({"event": "Received", "from_stage": None, "to_stage": None,
                        "by": "System", "at": _iso(doc.get("received_at") or doc.creation)})
        view["history"] = history
    return view


def personal_details(name):
    values = frappe.db.get_value(DOCTYPE, name, list(rules.PERSONAL_FIELDS), as_dict=True) or {}
    out = {field: values.get(field) or None for field in rules.PERSONAL_FIELDS}
    if out["date_of_birth"]:
        out["date_of_birth"] = str(getdate(out["date_of_birth"]))
    return out
