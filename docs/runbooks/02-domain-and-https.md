# 2. Domain and HTTPS

Gives the dashboard its web address (`<DASHBOARD_HOST>`, planned
`hiring.seqfast.com`, to be confirmed) and a free HTTPS certificate from
Let's Encrypt that renews by itself.

How it fits together: a normal web server (nginx) is installed on the
dashboard server. It holds the certificate, answers on ports 80 and 443, and
passes every request to the dashboard stack on `127.0.0.1:8090`.

**Before you start**

- Guide 1 is done, including the firewall (ports 80 and 443 open).
- You can sign in to the GoDaddy account that holds seqfast.com.
- `<DASHBOARD_HOST>` is confirmed with the manager.

---

## Step 1. Check where seqfast.com's DNS is managed

**(laptop)**

```bash
dig +short NS seqfast.com
```

**Check it worked:** names ending in `domaincontrol.com` mean GoDaddy manages
the DNS, and step 2 is done at GoDaddy. If you see other names (for example
the web host's), the record must be added there instead. Ask the person who
manages the domain. TODO(verify): the brief says DNS is at GoDaddy.

## Step 2. Add the DNS record at GoDaddy

Menu names on GoDaddy change from time to time; look for "DNS" or "Manage
DNS" for seqfast.com.

1. Sign in to GoDaddy. Open **My Products**, find **seqfast.com**, and open
   **DNS**.
2. Choose **Add New Record**.
3. Type: **A**. Name: **hiring** (the part before `.seqfast.com`; use the
   first part of `<DASHBOARD_HOST>`). Value: **`<SERVER_IP>`**. TTL:
   **1 hour**.
4. Save.

Do not change or delete any other record. The website and email depend on
them.

Add an **AAAA** record only if the server has an IPv6 address and the
hosting company confirms it works. Otherwise leave IPv6 out.

**Check it worked (laptop):** after a few minutes (up to one hour):

```bash
dig +short <DASHBOARD_HOST>
```

Prints `<SERVER_IP>` and nothing else.

## Step 3. Install nginx and certbot on the server

```bash
sudo apt-get install -y nginx certbot python3-certbot-nginx
```

**Check it worked:**

```bash
systemctl is-active nginx && certbot --version
```

Prints `active` and a certbot version.

## Step 4. Point nginx to the dashboard

This file sends every request for `<DASHBOARD_HOST>` to the dashboard stack.
The size limit (46 MB) lets a full application with 40 MB of files through.
The real visitor address is passed on, so the audit log and rate limits see
it.

Replace `<DASHBOARD_HOST>` before you run it:

```bash
sudo tee /etc/nginx/sites-available/hiring > /dev/null <<'EOF'
server {
    listen 80;
    listen [::]:80;
    server_name <DASHBOARD_HOST>;

    server_tokens off;
    client_max_body_size 46m;

    location /socket.io {
        proxy_pass http://127.0.0.1:8090;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }

    location / {
        proxy_pass http://127.0.0.1:8090;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}
EOF
```

```bash
sudo ln -s /etc/nginx/sites-available/hiring /etc/nginx/sites-enabled/hiring
```

```bash
sudo nginx -t && sudo systemctl reload nginx
```

**Check it worked:** `nginx -t` says `syntax is ok` and `test is successful`.
Then **(laptop)**:

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://<DASHBOARD_HOST>/login
```

Prints `200`.

`X-Forwarded-For $remote_addr` replaces anything the visitor sent, so nobody
can fake their IP address. Do not change it to `$proxy_add_x_forwarded_for`.

## Step 5. Get the certificate

Certbot asks for an email address for expiry warnings (use `<CERT_EMAIL>`)
and asks you to accept Let's Encrypt's terms. When asked, choose to
**redirect** HTTP to HTTPS.

```bash
sudo certbot --nginx -d <DASHBOARD_HOST>
```

**Check it worked:** certbot says `Successfully deployed certificate`. Then
**(laptop)**:

```bash
curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' http://<DASHBOARD_HOST>/login
```

Prints `301 https://<DASHBOARD_HOST>/login`.

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://<DASHBOARD_HOST>/login
```

Prints `200`. In a browser, `https://<DASHBOARD_HOST>/login` shows the
Sequoia sign-in page with a padlock and no warning.

## Step 6. Check automatic renewal

Let's Encrypt certificates last 90 days. The certbot package installs a
timer that renews them by itself, about 30 days before they expire.

```bash
systemctl list-timers certbot.timer
```

**Check it worked:** shows `certbot.timer` with a next run time.

```bash
sudo certbot renew --dry-run
```

**Check it worked:** ends with `Congratulations, all simulated renewals succeeded`.

```bash
sudo certbot certificates
```

Shows `<DASHBOARD_HOST>` and an expiry date about 90 days away. Guide 8 says
how to keep an eye on this.

## Step 7. Check the security headers and the sign-in cookie

The hardening review (phase 4, checkpoint 2, findings 3 and 10) asked for
these to be checked on the real server.

**(laptop)**

```bash
curl -sI https://<DASHBOARD_HOST>/login | grep -i -E '^(strict-transport-security|x-frame-options|x-content-type-options|referrer-policy|server):'
```

**Check it worked:** you see `strict-transport-security`, `x-frame-options`,
`x-content-type-options: nosniff` and `referrer-policy`. The `server:` line
says `nginx` with **no** version number.

Sign-in cookie: sign in once in a browser (after guide 6), open the browser's
developer tools, **Application** (Chrome) or **Storage** (Firefox), then
**Cookies**, and look at the cookie named `sid`.

**Check it worked:** `sid` has **Secure** and **HttpOnly** ticked.
TODO(verify): if Secure is not ticked, do not go live; ask a developer to
look at how the app server is told the request came over HTTPS
(`FORWARDED_ALLOW_IPS` of the backend service).

## Step 8. Check the real visitor IP reaches the dashboard

After guide 6 and guide 5, sign in to `https://<DASHBOARD_HOST>/hiring` as an
HR Admin and open **Audit log**.

**Check it worked:** your sign-in shows your office's public internet
address. If it shows an address starting with `172.` or `127.`, the IP
setting in guide 1, step 7 is wrong: the rate limits and the audit log would
then see every visitor as the same address. Do not go live until it is
fixed.
