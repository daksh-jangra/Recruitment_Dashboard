#!/usr/bin/env python3
"""End-to-end: local WordPress form -> outbox -> sender -> local HR dashboard.

Phase 2, checkpoint 4. Uses both local Docker stacks and fake data only.
WordPress must already be connected to the dashboard
(local-wp/connect-dashboard.sh). The test RESETS LOCAL WORDPRESS TEST STATE
(all transients and the local outbox), like wp-plugin/tests/run.sh, and briefly
STOPS parts of the local dashboard to simulate downtime; it always starts them
again.

    python3 e2e/test_wp_to_dashboard.py

Every check prints PASS or FAIL; the exit code is 1 if any check failed.
"""

import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WP = ROOT / "local-wp"
FRAPPE = ROOT / "local-frappe"
RUN = secrets.token_hex(3)
JOB = "tgt-math"
OUTBOX = "/var/sqf-outbox"
BACKUP = "/var/sqf-outbox-e2e-backup"  # inside the container, outside the outbox

results = []


def record(name, passed, detail=""):
    results.append((name, passed))
    print(f"  {'PASS' if passed else 'FAIL'}  {name}")
    if detail and not passed:
        print(f"        {detail}")


def section(title):
    print(f"\n## {title}")


def run(cmd, cwd, input_=None, check=True):
    out = subprocess.run(cmd, cwd=cwd, input=input_, capture_output=True, check=False)
    if check and out.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:6])} failed: {out.stderr.decode()[-600:]}")
    return out.stdout.decode()


def load_env(path):
    env = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


SITE = load_env(FRAPPE / ".env")["FRAPPE_SITE_NAME"]


# --- WordPress side -----------------------------------------------------------

def wp(*args):
    return run(["docker", "compose", "exec", "-T", "-u", "www-data", "wordpress", "wp", *args], WP)


def wp_eval(php):
    return wp("eval", php).strip()


def wp_root(*args):
    return run(["docker", "compose", "exec", "-T", "wordpress", *args], WP)


def page_id():
    return wp("post", "list", "--post_type=page", "--name=apply", "--field=ID").strip()


def submit(email, token=None):
    """Submits the real form over HTTP; returns status, reference, uuid, files."""
    args = {"email": email}
    if token:
        args["token"] = token
    out = run(
        ["docker", "compose", "exec", "-T", "-e", f"SQF_PAGE_ID={PAGE}", "wordpress",
         "php", "/opt/sqf-tests/e2e_submit.php", json.dumps(args)],
        WP,
    )
    return json.loads(out.strip().splitlines()[-1])


def outbox():
    """uuid -> meta (no applicant data in meta)."""
    php = (
        "$o = new SQF_Outbox( SQF_OUTBOX_DIR, array( ABSPATH ) ); $r = array();"
        "foreach ( $o->uuids() as $u ) { $m = $o->find( $u ); unset( $m['fingerprint'] ); $r[ $u ] = $m; }"
        "echo wp_json_encode( (object) $r );"
    )
    return json.loads(wp_eval(php))


def deliver():
    """One delivery run, as cron does it: the per-application events that are
    due, then the 5-minute delivery job (run now instead of waiting for its
    next slot; it still only sends applications whose retry time has come)."""
    wp("cron", "event", "run", "--due-now")
    wp("cron", "event", "run", "sqf_deliver_outbox")


def debug_log():
    return wp_root("sh", "-c", "cat /var/log/wordpress/debug.log 2>/dev/null || true")


# --- Dashboard side -----------------------------------------------------------

def site(code, service="queue-short", **params):
    """Runs Python in the Frappe site as Administrator; returns `result`.

    Uses a worker container, so it still works while the web backend is
    stopped for the downtime test.
    """
    script = (
        "import json, os, hashlib, frappe\n"
        "os.chdir('/home/frappe/frappe-bench/sites')\n"
        f"frappe.init(site={SITE!r}, sites_path='.')\n"
        "frappe.connect()\n"
        f"P = json.loads({json.dumps(json.dumps(params))})\n"
        "result = None\n"
        "try:\n"
        + "".join("    " + line + "\n" for line in code.strip().splitlines())
        + "finally:\n"
        "    frappe.destroy()\n"
        "print('@@RESULT@@' + json.dumps(result, default=str))\n"
    )
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", service, "env/bin/python", "-"],
        cwd=FRAPPE, input=script.encode(), capture_output=True, check=False,
    )
    for line in reversed(out.stdout.decode().splitlines()):
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    raise RuntimeError("site helper failed: " + out.stderr.decode()[-800:])


def applicants(uuid):
    return site(
        "result = frappe.get_all('Job Applicant', filters={'submission_uuid': P['u']},"
        " fields=['name', 'reference_number', 'email_id', 'job_title', 'received_at'])",
        u=uuid,
    )


def stored_files(name):
    """sha256 of every uploaded File attached to the applicant, and whether all are private.

    Leaves out the application record PDF (no attached field; checkpoint 4).
    `cleaned` lists files the virus-scan job re-saved without photo metadata
    (Hiring Document.metadata_removed), whose bytes change by design."""
    return site(
        "rows = frappe.get_all('File', filters={'attached_to_doctype': 'Job Applicant',"
        " 'attached_to_name': P['n'], 'attached_to_field': ['is', 'set']},"
        " fields=['name', 'is_private', 'file_url'])\n"
        "cleaned_urls = set(frappe.get_all('Hiring Document', filters={'applicant': P['n'], 'metadata_removed': 1},"
        " pluck='file_url'))\n"
        "def raw(n):\n"
        "    with open(frappe.get_doc('File', n).get_full_path(), 'rb') as f:\n"
        "        return f.read()\n"
        "kept = [r for r in rows if r.file_url not in cleaned_urls]\n"
        "result = {'sha256': sorted(hashlib.sha256(raw(r.name)).hexdigest() for r in kept),"
        " 'cleaned': len(rows) - len(kept),"
        " 'all_private': all(r.is_private for r in rows), 'count': len(rows)}",
        n=name,
    )


def count_run_applicants():
    return site(
        "result = frappe.db.count('Job Applicant', {'email_id': ['like', P['p']]})",
        p=f"e2e.{RUN}.%@example.test",
    )


def frappe_compose(*args):
    return run(["docker", "compose", *args], FRAPPE)


# --- Checks shared by the scenarios ------------------------------------------

def check_delivered(label, sub, email):
    """The application is in the dashboard exactly once, as submitted."""
    rows = applicants(sub["uuid"])
    record(f"{label}: exactly one record in the dashboard", len(rows) == 1, f"found {len(rows)}")
    if len(rows) != 1:
        return
    row = rows[0]
    record(f"{label}: dashboard record is named by the same reference the applicant saw ({sub['reference']})",
           row["name"] == sub["reference"] == row["reference_number"], f"name {row['name']}")
    record(f"{label}: email and job match what was submitted",
           row["email_id"] == email and row["job_title"] == JOB)
    record(f"{label}: received time recorded", bool(row["received_at"]))
    files = stored_files(row["name"])
    want = sorted(f["sha256"] for f in sub["files"])
    # Files not re-saved by the scan job must match exactly; photos it cleaned
    # of camera/location details differ by design (phase 3, checkpoint 4).
    exact = files["count"] == len(want) and all(h in want for h in files["sha256"])
    record(f"{label}: all {len(want)} files arrived (SHA-256 match, except {files['cleaned']} photo(s) re-saved without metadata)",
           exact, f"dashboard {files['count']} files")
    record(f"{label}: all files are private", files["all_private"])


# --- Scenarios ---------------------------------------------------------------

def test_normal_delivery():
    section("1. Normal delivery")
    email = f"e2e.{RUN}.1@example.test"
    sub = submit(email)
    record("form accepted the application and showed a reference", sub["http_status"] == 303 and bool(sub["reference"]),
           f"status {sub['http_status']}")
    record("the stored copy has the same reference as the confirmation page",
           sub["stored"] and sub.get("stored_reference") == sub["reference"])
    record("before delivery it is waiting in the outbox",
           outbox().get(sub["uuid"], {}).get("status") == "pending")
    deliver()
    record("after the delivery run the local copy is gone (confirmed by the dashboard)",
           sub["uuid"] not in outbox())
    check_delivered("normal", sub, email)
    record("WordPress log has a 'delivered … code=created' entry for this reference",
           any("event=delivered" in line and f"reference={sub['reference']}" in line and "code=created" in line
               for line in debug_log().splitlines()))
    return sub, email


def test_resubmit_after_delivery(first, email):
    section("2. Same form submitted again after it was delivered (double click, back button)")
    again = submit(email, token=first["token"])
    record("the applicant sees the same reference again", again["reference"] == first["reference"],
           f"got {again['reference']}")
    record("no second copy is queued in the outbox", again["uuid"] not in outbox())
    deliver()
    rows = applicants(first["uuid"])
    record("dashboard still has exactly one record", len(rows) == 1, f"found {len(rows)}")
    failed = [m for m in outbox().values() if m.get("status") == "failed"]
    record("no false 'failed' delivery for administrators", not failed, f"{len(failed)} failed")


def test_lost_reply():
    section("3. Reply lost: the dashboard saved it, WordPress did not hear back")
    email = f"e2e.{RUN}.2@example.test"
    sub = submit(email)
    src = f"{OUTBOX}/submissions/{sub['uuid']}"
    wp_root("sh", "-c", f"rm -rf {BACKUP} && mkdir -p {BACKUP} && cp -a {src} {BACKUP}/")
    try:
        deliver()
        record("first delivery confirmed", sub["uuid"] not in outbox())
        # Put the local copy back, as if the confirmation never arrived.
        wp_root("sh", "-c", f"cp -a {BACKUP}/{sub['uuid']} {OUTBOX}/submissions/")
        record("local copy restored (simulated lost reply)", sub["uuid"] in outbox())
        deliver()
        record("the retry is recognised as already received and the local copy removed",
               sub["uuid"] not in outbox())
        check_delivered("lost reply", sub, email)
        log = debug_log()
        record("the retry was logged as a duplicate, not a new application",
               any("event=delivered" in line and f"reference={sub['reference']}" in line and "code=duplicate" in line
                   for line in log.splitlines()))
    finally:
        wp_root("rm", "-rf", BACKUP)


def wait_healthy():
    frappe_compose("up", "-d", "--wait")


def test_downtime():
    section("4. Dashboard down: nothing lost, nothing duplicated")
    # The form accepts 5 applications per hour from one IP address, and every
    # test application comes from the same container: reset that counter.
    wp("transient", "delete", "--all")
    subs = []
    try:
        frappe_compose("stop", "backend")
        for n in (3, 4):
            email = f"e2e.{RUN}.{n}@example.test"
            subs.append((submit(email), email))
        record("the form still accepts applications while the dashboard's app server is down",
               all(s["http_status"] == 303 and s["reference"] for s, _ in subs))
        deliver()
        box = outbox()
        metas = [box.get(s["uuid"], {}) for s, _ in subs]
        # nginx answers 502, or drops the connection while the upstream is gone.
        record("app server down: both kept for a retry (502 or connection error)",
               all(m.get("status") == "pending" and m.get("attempts") == 1
                   and (m.get("last_error") == "http_502" or str(m.get("last_error", "")).startswith("transport_"))
                   for m in metas),
               json.dumps([{k: m.get(k) for k in ("status", "attempts", "last_error")} for m in metas]))

        frappe_compose("stop", "frontend")
        email = f"e2e.{RUN}.5@example.test"
        subs.append((submit(email), email))
        deliver()
        m = outbox().get(subs[-1][0]["uuid"], {})
        record("whole dashboard unreachable (network error): kept for a retry",
               m.get("status") == "pending" and m.get("attempts") == 1 and str(m.get("last_error", "")).startswith("transport_"),
               json.dumps({k: m.get(k) for k in ("status", "attempts", "last_error")}))
        record("retries wait: a second run right away does not hammer the dashboard",
               all(outbox()[s["uuid"]]["attempts"] == 1 for s, _ in subs))
        record("nothing reached the dashboard while it was down",
               all(applicants(s["uuid"]) == [] for s, _ in subs))
    finally:
        wait_healthy()
    record("dashboard back up", True)

    due = max(m.get("next_attempt_at", 0) for m in outbox().values())
    wait = max(0, due - int(time.time())) + 3
    print(f"        waiting {wait} s for the first retry to fall due (real backoff, no shortcuts)")
    time.sleep(wait)
    deliver()
    record("after the dashboard recovers, the next run delivers all three",
           not any(s["uuid"] in outbox() for s, _ in subs))
    for s, email in subs:
        check_delivered(f"downtime {s['reference']}", s, email)


def test_totals_and_logs(expected):
    section("5. Totals and logs")
    record(f"dashboard has exactly {expected} applications from this run (no duplicates, none lost)",
           count_run_applicants() == expected)
    record("outbox is empty", outbox() == {})
    log = debug_log()
    hits = [p for p in (f"e2e.{RUN}", "Testkumari", "9876543210", "98765 43210", "Fake Street", "122001")
            if p in log]
    record("WordPress debug log contains no applicant data", not hits, ", ".join(hits))
    frappe_logs = frappe_compose("logs", "--no-log-prefix", "--since", f"{int(time.time()) - STARTED + 60}s")
    record("dashboard container logs contain no applicant data from this run",
           f"e2e.{RUN}" not in frappe_logs and "Testkumari" not in frappe_logs)


def main():
    global PAGE, STARTED
    STARTED = int(time.time())
    if wp_eval("echo wp_get_environment_type();") != "local":
        sys.exit("Refusing to run: WordPress environment type is not 'local'.")
    if wp_eval("echo SQF_Delivery::config_error();") != "":
        sys.exit("WordPress is not connected to the dashboard: run local-wp/connect-dashboard.sh first.")
    PAGE = page_id()
    if not PAGE.isdigit():
        sys.exit("No 'apply' page: run sh wp-plugin/tests/run.sh once first.")
    print(f"Run id {RUN}; resetting local WordPress test state (transients, outbox).")
    wp("transient", "delete", "--all")
    wp_root("sh", "-c", f"rm -rf {OUTBOX}/submissions/* {OUTBOX}/locks/*")

    first, email = test_normal_delivery()
    test_resubmit_after_delivery(first, email)
    test_lost_reply()
    test_downtime()
    test_totals_and_logs(expected=5)

    failed = [name for name, ok in results if not ok]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    for name in failed:
        print(f"  - {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
