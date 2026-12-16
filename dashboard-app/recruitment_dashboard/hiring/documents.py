"""Uploaded documents: virus scanning, photo metadata removal, quarantine and
the versioned application record PDF (phase 3, checkpoint 4).

Runs in background jobs (worker processes), never in a web request:
  - after each application arrives (queued by api.ingest after the commit);
  - every 5 minutes (hooks.scheduler_events) for anything still waiting,
    including files that arrived before scanning existed.

Order for each file: scan with ClamAV first; only a clean image is then
opened by the image library and re-saved without hidden details (location,
camera, date). A file that fails the scan is moved to a quarantine folder that
nothing serves, and can never be opened from the HR screen. Until a file is
scanned it cannot be opened either.

Frappe stores identical content once, so several slots (even of different
applicants) can share one stored file: every row with the same file is
updated together.

Nothing here logs file contents, file names or personal details.
"""

import base64
import hashlib
import io
import os

import frappe
from frappe.utils import cint, now_datetime

from recruitment_dashboard.hiring import rules, scanner

APPLICANT = "Job Applicant"
DOC = "Hiring Document"
RECORD = "Application Record"
SYSTEM_USER = "Administrator"  # shown as "System" on the screen
PRIVATE_PREFIX = "/private/files/"
MAX_IMAGE_PIXELS = 50_000_000  # refuse decompression bombs
LOCK_SECONDS = 15 * 60
BATCH = 25


# --- files on disk ---------------------------------------------------------------

def private_path(file_url):
    """Absolute path of a private file, or None if the URL is not a plain private file."""
    if not isinstance(file_url, str) or not file_url.startswith(PRIVATE_PREFIX):
        return None
    name = file_url[len(PRIVATE_PREFIX):]
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return None
    return frappe.get_site_path("private", "files", name)


def quarantine_dir():
    path = frappe.get_site_path("private", "quarantine")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def read_file(file_url):
    path = private_path(file_url)
    if not path or not os.path.isfile(path):
        return None
    with open(path, "rb") as handle:
        return handle.read()


# --- tracking rows ---------------------------------------------------------------

def sync_rows(name):
    """One Hiring Document row per filled slot; a changed file starts again as Pending."""
    doc = frappe.db.get_value(APPLICANT, name, [f for f, _k, _l in rules.DOCUMENT_SLOTS], as_dict=True) or {}
    existing = {r.field: r for r in frappe.get_all(DOC, filters={"applicant": name}, fields=["name", "field", "file_url"])}
    for field, _key, _label in rules.DOCUMENT_SLOTS:
        url = doc.get(field)
        row = existing.get(field)
        if not url:
            if row:
                frappe.delete_doc(DOC, row.name, ignore_permissions=True, force=True)
            continue
        if row and row.file_url == url:
            continue
        # Same stored file already decided for another slot: reuse that result.
        known = frappe.get_all(DOC, filters={"file_url": url, "status": ["!=", rules.SCAN_PENDING]},
                               fields=["status", "finding", "engine", "scanned_at", "metadata_removed"], limit=1)
        values = dict(known[0]) if known else {"status": rules.SCAN_PENDING}
        values["file_url"] = url
        if row:
            frappe.db.set_value(DOC, row.name, values, update_modified=False)
        else:
            frappe.get_doc({"doctype": DOC, "applicant": name, "field": field, **values}).insert(ignore_permissions=True)


def _set_for_file(file_url, values):
    for row in frappe.get_all(DOC, filters={"file_url": file_url}, pluck="name"):
        frappe.db.set_value(DOC, row, values, update_modified=False)


def _event(name, event, detail=None):
    frappe.get_doc({"doctype": "Hiring Event", "applicant": name, "event": event,
                    "detail": detail, "user": SYSTEM_USER}).insert(ignore_permissions=True)


# --- scanning, quarantine, metadata ---------------------------------------------

def remove_image_metadata(path, ext):
    """Re-save a clean JPEG/PNG without EXIF, text or other metadata, keeping
    its orientation. Returns the new bytes, or None if it is not a readable image."""
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG"}[ext]
    try:
        with Image.open(path) as src:
            if src.format != fmt:
                return None
            src.load()
            clean = ImageOps.exif_transpose(src)
            if fmt == "JPEG" and clean.mode not in ("RGB", "L"):
                clean = clean.convert("RGB")
            out = io.BytesIO()
            # No exif / pnginfo / icc arguments: Pillow writes none of them.
            clean.save(out, fmt, **({"quality": 92} if fmt == "JPEG" else {"optimize": True}))
    except Exception:  # damaged or hostile image: leave it for HR to ask again
        return None
    return out.getvalue()


def _replace_content(file_url, content):
    """Write new bytes for a stored file and update every File record that uses it."""
    from frappe.core.doctype.file.utils import get_content_hash

    path = private_path(file_url)
    tmp = path + ".tmp"
    with open(tmp, "wb") as handle:
        handle.write(content)
    os.replace(tmp, path)
    for file_name in frappe.get_all("File", filters={"file_url": file_url}, pluck="name"):
        frappe.db.set_value("File", file_name, {"file_size": len(content), "content_hash": get_content_hash(content)},
                            update_modified=False)


def _quarantine(file_url, content):
    path = private_path(file_url)
    ext = rules.file_type(file_url) or "bin"
    target = os.path.join(quarantine_dir(), f"{hashlib.sha256(content).hexdigest()}.{ext}.held")
    os.replace(path, target)


def scanning_disabled():
    """True only when virus scanning is deliberately turned off.

    Controlled by RECRUITMENT_SCAN_DISABLED. An unset or empty value leaves
    scanning ON, so scanning can never be switched off by accident or by a
    missing config. When it is on, uploaded files are marked clean WITHOUT
    being scanned (the audit trail records "disabled" as the engine).
    """
    return os.environ.get("RECRUITMENT_SCAN_DISABLED", "").strip().lower() in ("1", "true", "yes", "on")


def scan_file(file_url):
    """Scan one stored file (shared by every slot using it). Raises ScannerUnavailable."""
    content = read_file(file_url)
    if content is None:
        # File missing on disk: keep it closed, never shown.
        _set_for_file(file_url, {"status": rules.SCAN_QUARANTINED, "finding": "File missing",
                                 "scanned_at": now_datetime()})
        return rules.SCAN_QUARANTINED
    if scanning_disabled():
        # Scanning is turned off: skip clamd entirely so the pipeline keeps
        # flowing (no scanner to reach, so no "unavailable" hold). The file is
        # accepted UNSCANNED and recorded with engine "disabled".
        engine = "disabled"
    else:
        engine = scanner.version()
        result, signature = scanner.scan_bytes(content)
        if result == "infected":
            _quarantine(file_url, content)
            _set_for_file(file_url, {"status": rules.SCAN_QUARANTINED, "finding": signature, "engine": engine,
                                     "scanned_at": now_datetime()})
            for row in frappe.get_all(DOC, filters={"file_url": file_url}, fields=["applicant", "field"]):
                _event(row.applicant, "Document held by virus scan", rules.SLOT_BY_FIELD.get(row.field, ("", row.field))[1])
            return rules.SCAN_QUARANTINED

    values = {"status": rules.SCAN_CLEAN, "finding": None, "engine": engine, "scanned_at": now_datetime()}
    ext = rules.file_type(file_url)
    if ext in ("jpg", "jpeg", "png"):
        cleaned = remove_image_metadata(private_path(file_url), ext)
        if cleaned is not None:
            _replace_content(file_url, cleaned)
            values["metadata_removed"] = 1
    _set_for_file(file_url, values)
    return rules.SCAN_CLEAN


def _lock(name):
    return bool(frappe.cache.set(frappe.cache.make_key(f"hiring:scan:{name}"), 1, ex=LOCK_SECONDS, nx=True))


def _unlock(name):
    frappe.cache.delete(frappe.cache.make_key(f"hiring:scan:{name}"))


def process_applicant(name):
    """Scan an applicant's waiting files, then create the first record if needed."""
    if not _lock(name):
        return
    try:
        sync_rows(name)
        frappe.db.commit()
        for row in frappe.get_all(DOC, filters={"applicant": name, "status": rules.SCAN_PENDING},
                                  fields=["name", "file_url", "attempts"]):
            # Another slot may have shared this file and been scanned just now.
            if frappe.db.get_value(DOC, row.name, "status") != rules.SCAN_PENDING:
                continue
            frappe.db.set_value(DOC, row.name, "attempts", cint(row.attempts) + 1, update_modified=False)
            scan_file(row.file_url)
            frappe.db.commit()
        waiting = frappe.db.count(DOC, {"applicant": name, "status": rules.SCAN_PENDING})
        if not waiting and not frappe.db.exists(RECORD, {"applicant": name}):
            create_record(name, SYSTEM_USER)
            frappe.db.commit()
    finally:
        _unlock(name)


def queue_applicant(name):
    """Called by the ingest endpoint; the job starts after the request commits."""
    frappe.enqueue("recruitment_dashboard.hiring.documents.process_applicant", queue="long",
                   name=name, enqueue_after_commit=True, job_id=f"hiring-scan-{name}", deduplicate=True)


def process_waiting(limit=BATCH):
    """Scheduler job: applicants from the form with files not yet scanned or no record yet."""
    names = frappe.db.sql(
        """select ja.name from `tabJob Applicant` ja
           where left(ja.reference_number, 4) = 'SQF-'
             and (exists (select 1 from `tabHiring Document` d where d.applicant = ja.name and d.status = 'Pending')
                  or not exists (select 1 from `tabApplication Record` r where r.applicant = ja.name))
           order by ja.creation limit %(limit)s""",
        {"limit": int(limit)},
        pluck=True,
    )
    for name in names:
        try:
            process_applicant(name)
        except scanner.ScannerUnavailable:
            frappe.db.rollback()
            return  # scanner down: try again next run; nothing is shown meanwhile
        except Exception:
            # One broken application must not hold up the others. The error log
            # names only the reference (record name), never personal details.
            frappe.db.rollback()
            frappe.log_error(title=f"Hiring document processing failed: {name}")
            frappe.db.commit()
    return len(names)


# --- application record PDF -------------------------------------------------------

def _mask_dob(value):
    return "•• / •• / ••••" if value else "-"


def _signature_data_uri(name, signature_url):
    if not signature_url:
        return None
    row = frappe.db.get_value(DOC, {"applicant": name, "field": "declaration_signature"}, "status")
    ext = rules.file_type(signature_url)
    if row != rules.SCAN_CLEAN or ext not in ("png", "jpg", "jpeg"):
        return None
    content = read_file(signature_url)
    if not content:
        return None
    mime = rules.VIEWABLE_TYPES[ext]
    return f"data:{mime};base64,{base64.b64encode(content).decode()}"


def record_context(name, version, generated_by):
    from recruitment_dashboard.hiring.applicants import CATEGORY_LABELS, LEVEL_LABELS, LEVEL_ORDER

    doc = frappe.get_doc(APPLICANT, name)
    job_title = frappe.db.get_value("Job Opening", doc.job_title, "job_title") if doc.job_title else None
    quals = sorted(doc.get("qualifications") or [],
                   key=lambda q: (LEVEL_ORDER.index(q.level) if q.level in LEVEL_ORDER else 99, q.idx))
    return {
        "reference": doc.reference_number,
        "version": version,
        "template_version": rules.RECORD_TEMPLATE_VERSION,
        "generated_at": now_datetime().strftime("%d %b %Y, %H:%M"),
        "generated_by": "System" if generated_by == SYSTEM_USER else (
            frappe.db.get_value("User", generated_by, "full_name") or "HR"),
        "applicant_name": doc.applicant_name,
        "email": doc.email_id,
        "job_title": job_title or doc.designation or doc.job_title,
        "category": CATEGORY_LABELS.get(doc.get("job_category"), doc.get("job_category") or ""),
        "submitted_at": doc.get("submitted_at").strftime("%d %b %Y, %H:%M") if doc.get("submitted_at") else "-",
        "masked": {
            "date_of_birth": _mask_dob(doc.get("date_of_birth")),
            "mobile": rules.mask_phone(doc.get("phone_number")),
            "father_husband_name": "••••••••" if doc.get("father_husband_name") else "-",
            "address": "••••••••" if doc.get("address_line1") else "-",
        },
        "qualifications": [
            {"level": LEVEL_LABELS.get(q.level, q.level), "qualification": q.qualification,
             "board": q.board_institute_university, "year": q.passing_year or "", "result": q.percentage_grade,
             "subjects": q.subjects}
            for q in quals
        ],
        "is_fresher": bool(doc.get("is_fresher")),
        "experience_months": cint(doc.get("total_experience_months")),
        "experiences": [
            {"designation": e.designation, "organization": e.organization, "post_held": e.post_held,
             "from_month": e.from_month, "to_month": "Current job" if e.current else e.to_month,
             "total_months": cint(e.total_months)}
            for e in doc.get("experiences") or []
        ],
        "declaration": {
            "version": doc.get("declaration_text_version"),
            "text": doc.get("declaration_text"),
            "accepted": bool(doc.get("declaration_accepted")),
            "typed_name": doc.get("declaration_typed_name"),
            "signature": _signature_data_uri(name, doc.get("declaration_signature")),
            "signature_provided": bool(doc.get("declaration_signature")),
        },
        "talent_pool_consent": bool(doc.get("talent_pool_consent")),
    }


def create_record(name, user):
    """Create the next version of the application record. Old versions are never changed."""
    from frappe.utils.pdf import get_pdf

    # Two at once (two admins, or "Create again" while the first record is
    # being made) must not both write the same version (review 2026-12-04):
    # lock the applicant until this transaction ends, then read the latest
    # version with a locking read, which sees what the other one committed.
    frappe.db.sql("select name from `tabJob Applicant` where name = %(n)s for update", {"n": name})
    version = cint(frappe.db.sql("select max(version) from `tabApplication Record` where applicant = %(n)s for update",
                                 {"n": name})[0][0]) + 1
    context = record_context(name, version, user)
    html = frappe.render_template("templates/hiring/record.html", context, is_path=True)
    pdf = get_pdf(html, options={"page-size": "A4", "margin-top": "14mm", "margin-bottom": "14mm",
                                 "margin-left": "14mm", "margin-right": "14mm"})
    file_doc = frappe.get_doc({
        "doctype": "File",
        "file_name": f"{context['reference']}-record-v{version}.pdf",
        "content": pdf,
        "is_private": 1,
        "attached_to_doctype": APPLICANT,
        "attached_to_name": name,
    })
    file_doc.flags.ignore_permissions = True
    file_doc.insert(ignore_permissions=True)
    record = frappe.get_doc({
        "doctype": RECORD,
        "applicant": name,
        "version": version,
        "template_version": rules.RECORD_TEMPLATE_VERSION,
        "sha256": hashlib.sha256(pdf).hexdigest(),
        "file_url": file_doc.file_url,
        "size": len(pdf),
        "created_by": user,
    }).insert(ignore_permissions=True)
    frappe.get_doc({"doctype": "Hiring Event", "applicant": name, "event": "Application record created",
                    "detail": f"version {version}", "user": user}).insert(ignore_permissions=True)
    return record


# --- reading for the screen -------------------------------------------------------

def document_rows(name):
    """Slots in display order with scan state; no file names."""
    doc = frappe.db.get_value(APPLICANT, name, [f for f, _k, _l in rules.DOCUMENT_SLOTS], as_dict=True) or {}
    states = {r.field: r for r in frappe.get_all(
        DOC, filters={"applicant": name}, fields=["field", "file_url", "status", "metadata_removed"])}
    urls = [doc.get(f) for f, _k, _l in rules.DOCUMENT_SLOTS if doc.get(f)]
    sizes = {}
    if urls:
        for url, size in frappe.get_all("File", filters={"file_url": ["in", urls]},
                                        fields=["file_url", "file_size"], as_list=True):
            sizes[url] = cint(size)
    first = {}
    out = []
    names = _proof_row_names(name) if any(doc.get(f) for f in _ROW_PROOFS) else {}
    for field, key, label in rules.DOCUMENT_SLOTS:
        url = doc.get(field)
        if not url:
            continue
        if names.get(field):
            # "Proof of job 2 (Acme School)": the organisation or qualification
            # the applicant typed, so HR can see which row the file belongs to.
            label = f"{label} ({names[field]})"
        state = states.get(field)
        status = state.status if state and state.file_url == url else rules.SCAN_PENDING
        ext = rules.file_type(url)
        out.append({
            "slot": key,
            "label": label,
            "type": (ext or "file").upper().replace("JPEG", "JPG"),
            "size": sizes.get(url),
            "status": status,
            "metadata_removed": bool(state and state.metadata_removed),
            "same_as": first.get(url),
            "can_open": status == rules.SCAN_CLEAN and ext is not None,
        })
        first.setdefault(url, label)
    return out


_ROW_PROOFS = tuple(f for f, _k, _l in rules.PROOF_SLOTS if f.startswith(("proof_additional_", "proof_experience_")))


def _proof_row_names(name):
    """proof field -> organisation (jobs) or qualification name (additional rows), in row order."""
    out = {}
    jobs = frappe.get_all("Applicant Experience", filters={"parent": name, "parenttype": APPLICANT},
                          fields=["organization"], order_by="idx asc")
    for n, row in enumerate(jobs, start=1):
        out[f"proof_experience_{n}"] = row.organization
    extra = frappe.get_all("Applicant Qualification",
                           filters={"parent": name, "parenttype": APPLICANT, "level": "additional"},
                           fields=["qualification"], order_by="idx asc")
    for n, row in enumerate(extra, start=1):
        out[f"proof_additional_{n}"] = row.qualification
    return out


def record_rows(name):
    return [
        {"version": r.version, "template_version": r.template_version, "sha256": r.sha256,
         "size": r.size, "created_at": r.creation.isoformat(timespec="minutes")}
        for r in frappe.get_all(RECORD, filters={"applicant": name},
                                fields=["version", "template_version", "sha256", "size", "creation"],
                                order_by="version desc")
    ]
