# Local copy of the live seqfast.com web stack (checked 2026-12-01):
# Apache with mod_php 8.0.15 and WordPress 6.8.5. Local development only.
FROM php:8.0.15-apache

# PHP extensions WordPress recommends. TODO(verify): compare with the live
# server's web PHP module list (`php -m` under Apache) and add anything missing.
# Debian 11 (the base of this image) has moved to archive.debian.org.
RUN set -eux; \
    printf '%s\n' \
        'deb http://archive.debian.org/debian bullseye main' \
        'deb http://archive.debian.org/debian bullseye-updates main' \
        'deb http://archive.debian.org/debian-security bullseye-security main' \
        > /etc/apt/sources.list; \
    apt-get -o Acquire::Check-Valid-Until=false update; \
    apt-get install -y --no-install-recommends \
        libfreetype6-dev libjpeg62-turbo-dev libpng-dev libwebp-dev \
        libicu-dev libzip-dev; \
    docker-php-ext-configure gd --with-freetype --with-jpeg --with-webp; \
    docker-php-ext-install -j"$(nproc)" bcmath exif gd intl mysqli opcache zip; \
    rm -rf /var/lib/apt/lists/*

# WordPress core, pinned and checked against wordpress.org's published SHA-1.
ARG WP_VERSION=6.8.5
ARG WP_SHA1=c2e2a7febe4f9024f0007e4e128187ccd2e37d76
RUN set -eux; \
    curl -fsSL -o /tmp/wordpress.tar.gz "https://wordpress.org/wordpress-${WP_VERSION}.tar.gz"; \
    echo "${WP_SHA1}  /tmp/wordpress.tar.gz" | sha1sum -c -; \
    tar -xzf /tmp/wordpress.tar.gz -C /var/www/html --strip-components=1; \
    rm /tmp/wordpress.tar.gz

# WP-CLI, pinned and checked against the release's published SHA-512.
ARG WPCLI_VERSION=2.12.0
ARG WPCLI_SHA512=be928f6b8ca1e8dfb9d2f4b75a13aa4aee0896f8a9a0a1c45cd5d2c98605e6172e6d014dda2e27f88c98befc16c040cbb2bd1bfa121510ea5cdf5f6a30fe8832
RUN set -eux; \
    curl -fsSL -o /usr/local/bin/wp \
        "https://github.com/wp-cli/wp-cli/releases/download/v${WPCLI_VERSION}/wp-cli-${WPCLI_VERSION}.phar"; \
    echo "${WPCLI_SHA512}  /usr/local/bin/wp" | sha512sum -c -; \
    chmod 0755 /usr/local/bin/wp

COPY wp-config.php /var/www/html/wp-config.php
COPY php-local.ini /usr/local/etc/php/conf.d/zz-local.ini

# Core files stay owned by root (read-only to the web server). Only uploads,
# the private outbox (outside the web root), and the debug log are writable.
RUN set -eux; \
    mkdir -p /var/www/html/wp-content/uploads /var/sqf-outbox /var/log/wordpress; \
    chown www-data:www-data /var/www/html/wp-content/uploads /var/sqf-outbox /var/log/wordpress; \
    chmod 0700 /var/sqf-outbox; \
    chmod 0750 /var/log/wordpress
