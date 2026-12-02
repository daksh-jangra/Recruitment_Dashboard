# syntax=docker/dockerfile:1
# Adds the recruitment_dashboard app and libmagic (needed by python-magic for
# upload content checks) to the official layered Frappe image.
# Built by ../build.sh; the app source comes from the "app" build context
# (../../dashboard-app), so no repository token is needed.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

USER root
RUN apt-get update \
  && apt-get install -y --no-install-recommends libmagic1 \
  && rm -rf /var/lib/apt/lists/*

USER frappe
WORKDIR /home/frappe/frappe-bench

# Copy only the app's package files (not its tests).
COPY --from=app --chown=frappe:0 pyproject.toml setup.py MANIFEST.in README.md apps/recruitment_dashboard/
COPY --from=app --chown=frappe:0 recruitment_dashboard apps/recruitment_dashboard/recruitment_dashboard

# Install the app into the bench's Python environment the way "bench get-app"
# does (editable install from apps/), then make the files group-writable like
# the rest of the official image.
RUN find apps/recruitment_dashboard -name '__pycache__' -prune -exec rm -rf {} + \
  && env/bin/python -m pip install --no-cache-dir -e apps/recruitment_dashboard \
  && chmod -R g=u apps/recruitment_dashboard
