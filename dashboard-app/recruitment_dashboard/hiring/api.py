"""Data methods for the HR screen. Each one checks the caller's role first.

HR roles have no document permissions, so Frappe's generic APIs refuse them;
these methods read the data on their behalf and return only what the role may
see. Read-only methods accept GET only; methods that change data will accept
POST only (Frappe checks the CSRF token on POST, never on GET).

Nothing here returns personal details (date of birth, mobile, address,
father's/husband's name) or applicant emails.
"""

from datetime import timedelta

import frappe
from frappe.utils import add_days, getdate, now_datetime

from recruitment_dashboard.hiring.rules import STAGES, can_open


def require_screen(screen):
    """Refuse the call unless the signed-in user may open this screen."""
    if frappe.session.user == "Guest" or not can_open(screen, frappe.get_roles()):
        raise frappe.PermissionError("Not permitted.")


def _week(today):
    start = today - timedelta(days=today.weekday())  # Monday
    return start, add_days(start, 6)


def _count(sql, values=None):
    return int(frappe.db.sql(sql, values or {})[0][0] or 0)


@frappe.whitelist(methods=["GET"])
def get_home():
    """Counts for the Home screen (HR Admin, HR Manager, Auditor)."""
    require_screen("home")

    now = now_datetime()
    today = getdate(now)
    week_start, week_end = _week(today)
    month_start = today.replace(day=1)
    values = {
        "week_start": week_start,
        "week_end": week_end,
        "month_start": month_start,
        "today": today,
        "three_days_ago": now - timedelta(days=3),
    }

    stages = dict.fromkeys(STAGES, 0)
    for stage, count in frappe.db.sql(
        """select coalesce(nullif(hr_stage, ''), 'New') as stage, count(*)
           from `tabJob Applicant` group by stage"""
    ):
        if stage in stages:
            stages[stage] += int(count)

    received = "date(coalesce(received_at, creation))"
    stage_date = "date(coalesce(hr_stage_since, received_at, creation))"
    live_interview = "docstatus < 2"

    details = {
        "new_this_week": _count(
            f"select count(*) from `tabJob Applicant` where {received} >= %(week_start)s", values
        ),
        "under_review_over_3_days": _count(
            """select count(*) from `tabJob Applicant`
               where hr_stage = 'Under review'
                 and coalesce(hr_stage_since, received_at, creation) < %(three_days_ago)s""",
            values,
        ),
        "shortlisted_without_interview": _count(
            f"""select count(*) from `tabJob Applicant` ja
                where ja.hr_stage = 'Shortlisted'
                  and not exists (select 1 from `tabInterview` i
                                  where i.job_applicant = ja.name and i.{live_interview})"""
        ),
        "interviews_this_week": _count(
            f"""select count(*) from `tabInterview`
                where {live_interview} and scheduled_on between %(week_start)s and %(week_end)s""",
            values,
        ),
        "interviews_today": _count(
            f"select count(*) from `tabInterview` where {live_interview} and scheduled_on = %(today)s",
            values,
        ),
        "feedback_waiting": _count(
            f"""select count(*) from `tabInterview`
                where {live_interview} and status = 'Pending' and scheduled_on < %(today)s""",
            values,
        ),
        "rejected_this_week": _count(
            f"""select count(*) from `tabJob Applicant`
                where hr_stage = 'Rejected' and {stage_date} >= %(week_start)s""",
            values,
        ),
        "joined_this_month": _count(
            f"""select count(*) from `tabJob Applicant`
                where hr_stage = 'Joined' and {stage_date} >= %(month_start)s""",
            values,
        ),
    }

    # Applicants by job role (matched by Job Opening ID, never by title).
    titles = dict(frappe.get_all("Job Opening", fields=["name", "job_title"], as_list=True))
    by_job = {}
    for job_id, stage, count in frappe.db.sql(
        """select job_title, coalesce(nullif(hr_stage, ''), 'New') as stage, count(*)
           from `tabJob Applicant` group by job_title, stage"""
    ):
        row = by_job.setdefault(
            job_id,
            {"job_id": job_id, "title": titles.get(job_id) or job_id or "-", "counts": dict.fromkeys(STAGES, 0), "total": 0},
        )
        if stage in row["counts"]:
            row["counts"][stage] += int(count)
        row["total"] += int(count)
    by_role = sorted(by_job.values(), key=lambda row: (-row["total"], row["title"]))

    # Today's interviews: time, candidate name, job role, round. No contact details.
    today_list = []
    for iv in frappe.db.sql(
        f"""select i.from_time, i.to_time, i.interview_round, ja.applicant_name, ja.name, ja.job_title
            from `tabInterview` i join `tabJob Applicant` ja on ja.name = i.job_applicant
            where i.{live_interview} and i.scheduled_on = %(today)s
            order by i.from_time""",
        values,
        as_dict=True,
    ):
        today_list.append({
            "from_time": str(iv.from_time or "")[:5],
            "to_time": str(iv.to_time or "")[:5],
            "round": iv.interview_round,
            "applicant_name": iv.applicant_name,
            "reference": iv.name,
            "job_title": titles.get(iv.job_title) or iv.job_title,
        })

    return {
        "today": str(today),
        "week_start": str(week_start),
        "week_end": str(week_end),
        "stages": stages,
        "total": sum(stages.values()),
        "details": details,
        "by_role": by_role,
        "total_posts": len(titles),
        "interviews_today": today_list,
    }
