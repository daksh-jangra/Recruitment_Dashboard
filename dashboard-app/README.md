# Recruitment Dashboard Frappe app

This source targets Frappe, ERPNext, and HRMS `version-15`. The Job Applicant
DocType fields used here were checked against the HRMS `version-15` source.
Changing release branches requires rechecking compatibility before migration.

## Local Bench commands

The local stack, site creation and app installation are scripted in
`local-frappe/` (see `local-frappe/README.md`). The app is baked into the
`sqf-frappe-app` image; after changing app code, rebuild that layer and
restart, then migrate:

```sh
cd local-frappe
docker compose --profile build build frappe-app && docker compose up -d --wait
docker compose exec backend bench --site hr.localhost migrate
```

Frappe's documented scaffold command, if creating a new app rather than using
this checked-in app source, is:

```sh
bench new-app recruitment_dashboard
```

Do not run `bench new-app` over this existing source. Do not run these commands
against a production site until the production go/no-go checklist passes.
App publisher and license metadata remain unset until confirmed.

## Applicant form section order

1. Standard Job Applicant details: candidate name, email, mobile, and the
   existing `job_title` link to Job Opening.
2. Candidate Details: date of birth, father's/husband's name, address
   (line 1, line 2, city, state, PIN code).
3. Qualifications: child table (`Applicant Qualification`).
4. Experience: fresher flag, total months, child table (`Applicant Experience`).
5. Current Employment: current and expected CTC (lakh per year), notice period.
6. Documents: photo and the optional certificate slots (two each).
7. Declaration: declaration text, text version, accepted flag, typed name,
   signature image (all read-only), talent-pool consent.
8. Submission Metadata: submission UUID, reference number, form version, job
   category, submitted and received times, submitted IP (all read-only).
9. Remaining standard HRMS Job Applicant fields.

The fields follow the plugin's outbox record one for one (`sqf-outbox-v1`, see
`docs/ingest_api.md`). The CV is stored in the standard
`resume_attachment` field.

`submission_uuid` and `reference_number` are unique fields, and each Job
Applicant record is **named** by its `SQF-…` reference. The ingest endpoint
(`api.py`) treats a repeat of the same submission as a duplicate and returns
the existing record; this was tested on the local version-15 site, including
parallel requests. All uploaded files are stored as **private** File records
attached to the applicant.

## Reproducibility and tests

The two child DocTypes are stored as app DocType JSON; Job Applicant additions
are stored as a `Custom Field` fixture. One patch
(`patches/v0_2/remove_combined_address_field.py`) removes the old single
`address` field when migrating from the phase 2 checkpoint 2 schema. Frappe
does not drop the old database columns; they stay empty.

From the project root, run the schema, security and plugin-contract tests with
(no Frappe site needed):

```sh
python3 -m unittest discover -s dashboard-app/tests -v
```
