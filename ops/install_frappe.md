# Production Frappe, ERPNext, and HRMS installation

> **Do not run the installation until the preflight values below are confirmed.**
> The dashboard server's OS, RAM, domain, Frappe release, and backup destination
> have not been supplied. The macOS workstation running this project is not
> evidence of the dashboard server's OS.

## Confirm before installation

| Item | Required decision |
| --- | --- |
| Server OS and release | Run `lsb_release -a` on the dashboard server. The current Frappe installation guide recommends Debian 13+ or Ubuntu 24.04+; verify compatibility for the selected Frappe release before proceeding. |
| RAM and storage | Run `free -h` and check available disk space. `TODO(verify):` confirm sizing against expected applicants, uploaded files, workers, and backup volume; no sizing value has been provided. |
| Domain and DNS | Replace `<HR_DOMAIN>` with the chosen domain and confirm its DNS A/AAAA records point to this server. |
| Frappe release | Choose one compatible, supported release branch for Frappe, ERPNext, and HRMS. Do not install an unpinned development branch. `TODO(verify):` confirm the branch compatibility matrix and exact Bench branch-option syntax against the chosen Bench version. |
| Server access | Confirm a non-root `frappe` user, an administrator account for setup, and the actual SSH port/source range. |
| Backups | Select a private off-server destination and confirm encryption, access controls, 30-day retention, and a tested restore procedure. The destination is currently unknown. |
| Domain/email ownership | Confirm authority to issue a Let's Encrypt certificate and a monitored certificate-renewal path. |

## Support and deployment choice

Frappe's current [production setup guide](https://docs.frappe.io/framework/user/en/bench/guides/setup-production)
warns against bare-metal installations and recommends Docker. This runbook
documents Bench because that is the requested deployment method; record and
accept that operational tradeoff before proceeding.

Use the official [installation guide](https://docs.frappe.io/framework/user/en/installation)
and [production setup guide](https://docs.frappe.io/framework/user/en/production-setup)
for the selected release. Dependency requirements vary by release. As currently
documented, Frappe v14/v15 and v16/develop have different MariaDB, Python,
Node.js, Redis/Valkey, Yarn, and pip requirements. Do not mix the versions from
different rows or copy an OS package list from an unrelated release.

## 1. Prepare the server

1. Apply OS security updates and confirm the server is a supported Linux
   distribution/release for the selected Frappe branch.
2. Create and use a dedicated, non-root `frappe` account for Bench and app
   processes. Use administrator privileges only for OS packages, service
   configuration, firewall changes, and the documented production setup.
3. Configure the provider firewall and host firewall to allow inbound TCP only
   on the actual SSH port and ports 80 and 443. Do not expose MariaDB, Redis,
   or internal application ports. Restrict SSH to trusted source addresses
   wherever possible.
4. If using UFW on Debian/Ubuntu, first substitute the real SSH port and ensure
   the active SSH session will remain allowed. Apply and verify equivalent
   rules at the hosting provider:

   ```sh
   SSH_PORT='<confirmed-ssh-port>'
   sudo ufw default deny incoming
   sudo ufw default allow outgoing
   sudo ufw allow "${SSH_PORT}/tcp"
   sudo ufw allow 80/tcp
   sudo ufw allow 443/tcp
   sudo ufw enable
   sudo ufw status verbose
   ```

5. Install the release-specific packages using the commands in the official
   Frappe installation guide. That guide currently lists Git, Redis, and
   MariaDB packages for Debian/Ubuntu. Complete MariaDB's secure initial
   configuration when required by the OS installer. Keep MariaDB and Redis
   bound to localhost/private interfaces; verify their effective configuration
   instead of assuming package defaults.
6. Install the exact Python, Node.js, package-manager, and other dependencies
   required by the chosen release. `TODO(verify):` confirm the current Bench
   Easy Install procedure and its source/revision for this OS before running it.

## 2. Install Bench and production services

Use the official [Bench production setup instructions](https://docs.frappe.io/framework/user/en/production-setup)
for the confirmed OS and release. The documented Easy Install invocation is:

```sh
sudo python install.py --production --user frappe
```

Run this only from the official installer source and only after verifying that
the current installer supports the confirmed OS and selected release. Do not
run an unreviewed installer downloaded from an unofficial mirror.

The production setup must configure and enable MariaDB, Redis, nginx, and
Supervisor for the bench. The official guide documents `bench setup supervisor`
and `bench setup nginx` for generating those configurations. Do not expose
service ports publicly. Verify the generated configuration, enabled services,
and process status using the commands appropriate to the confirmed OS.

## 3. Create the site and install apps

Run Bench commands as the dedicated `frappe` user. First establish a bench on
the selected, verified Frappe branch. `TODO(verify):` confirm the exact branch
pinning syntax for the installed Bench version before initializing a production
bench. Fetch ERPNext and HRMS from their official repositories using the
release-matched instructions. `bench get-app` is documented by Frappe, but the
exact branch-pinning options must be verified for the installed Bench version;
do not use an unpinned default branch.

After confirming the site and app setup syntax, the documented site commands
are:

```sh
cd <confirmed-bench-directory>
bench new-site <HR_DOMAIN>
bench --site <HR_DOMAIN> install-app erpnext
bench --site <HR_DOMAIN> install-app hrms
```

Do not put database passwords, API keys, applicant data, or other secrets in
shell arguments, source files, or this runbook. Use the supported
secret-management mechanism only after verifying how it works for the selected
Frappe release.

## 4. Configure HTTPS and verify production

1. Confirm DNS resolves to this server and inbound ports 80 and 443 are
   reachable. Keep port 80 available for certificate issuance/renewal and
   HTTP-to-HTTPS redirection.
2. Follow the official [Let's Encrypt Bench guide](https://docs.frappe.io/framework/user/en/bench/guides/lets-encrypt-ssl-setup).
   It documents `sudo -H bench setup lets-encrypt <site-name>` and says the
   command configures a root crontab entry for renewal. Use the confirmed
   domain and site name; verify renewal is scheduled and test the documented
   renewal process for the installed version.
3. Confirm nginx serves the site over HTTPS, HTTP redirects to HTTPS, and the
   certificate is valid. Confirm the application workers and scheduled
   processes are running under Supervisor.
4. Confirm MariaDB and Redis are not reachable from the public internet and
   that the firewall still allows inbound only on SSH, 80, and 443.
5. Before real applicant data is accepted, verify private document access,
   role restrictions (HR Admin and HR Manager only for sensitive fields),
   no Aadhaar collection, no PII in logs or email, HMAC request verification,
   idempotency, and the 5 MB per-file limit. `TODO(verify):` validate each
   behavior against the actual HRMS/Frappe release and custom application.
6. Configure encrypted off-server backups with 30-day retention and complete a
   restore rehearsal before production. `TODO(verify):` use the official
   backup/restore procedure for the selected Bench version; the destination is
   not yet known.
7. Enforce the 12-month rejected-application retention policy only after the
   application's deletion/export behavior has been tested and documented.

## References

- [Frappe installation and release prerequisites](https://docs.frappe.io/framework/user/en/installation)
- [Frappe production setup](https://docs.frappe.io/framework/user/en/production-setup)
- [Bench production setup (nginx and Supervisor)](https://docs.frappe.io/framework/user/en/bench/guides/setup-production)
- [Let's Encrypt with Bench](https://docs.frappe.io/framework/user/en/bench/guides/lets-encrypt-ssl-setup)
- [Frappe HRMS source and installation instructions](https://github.com/frappe/hrms)
