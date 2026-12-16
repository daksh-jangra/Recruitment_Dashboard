<?php
/**
 * Server configuration for the application form (2026-12-16). Secrets and
 * settings come from environment variables that Docker Compose fills from the
 * gitignored local-wp/.env on the server. Nothing secret is stored here.
 */
function sqf_env( $name ) {
	$value = getenv( $name );
	if ( false === $value || '' === $value ) {
		error_log( 'wp-config: missing environment variable ' . $name );
		http_response_code( 500 );
		exit( "Configuration error.\n" );
	}
	return $value;
}

define( 'DB_NAME', sqf_env( 'DB_NAME' ) );
define( 'DB_USER', sqf_env( 'DB_USER' ) );
define( 'DB_PASSWORD', sqf_env( 'DB_PASSWORD' ) );
define( 'DB_HOST', 'db' );
define( 'DB_CHARSET', 'utf8mb4' );
define( 'DB_COLLATE', '' );

define( 'AUTH_KEY', sqf_env( 'WP_AUTH_KEY' ) );
define( 'SECURE_AUTH_KEY', sqf_env( 'WP_SECURE_AUTH_KEY' ) );
define( 'LOGGED_IN_KEY', sqf_env( 'WP_LOGGED_IN_KEY' ) );
define( 'NONCE_KEY', sqf_env( 'WP_NONCE_KEY' ) );
define( 'AUTH_SALT', sqf_env( 'WP_AUTH_SALT' ) );
define( 'SECURE_AUTH_SALT', sqf_env( 'WP_SECURE_AUTH_SALT' ) );
define( 'LOGGED_IN_SALT', sqf_env( 'WP_LOGGED_IN_SALT' ) );
define( 'NONCE_SALT', sqf_env( 'WP_NONCE_SALT' ) );
$table_prefix = 'wp_';

// Behind the host Apache, which ends https and sets X-Forwarded-Proto.
if ( isset( $_SERVER['HTTP_X_FORWARDED_PROTO'] ) && 'https' === $_SERVER['HTTP_X_FORWARDED_PROTO'] ) {
	$_SERVER['HTTPS'] = 'on';
}
define( 'WP_HOME', sqf_env( 'WP_HOME' ) );
define( 'WP_SITEURL', sqf_env( 'WP_HOME' ) );
define( 'FORCE_SSL_ADMIN', true );

define( 'WP_ENVIRONMENT_TYPE', 'production' );
define( 'WP_DEBUG', true ); // Logged to a file only, never shown.
define( 'WP_DEBUG_LOG', '/var/log/wordpress/debug.log' );
define( 'WP_DEBUG_DISPLAY', false );
@ini_set( 'display_errors', '0' );

define( 'AUTOMATIC_UPDATER_DISABLED', true );
define( 'WP_AUTO_UPDATE_CORE', false );
define( 'DISALLOW_FILE_EDIT', true );
define( 'DISALLOW_FILE_MODS', true );

define( 'SQF_OUTBOX_DIR', '/var/sqf-outbox' );
// The host Apache reaches this container through the network gateway; only
// then is X-Forwarded-For (the visitor's address) believed.
define( 'SQF_TRUSTED_PROXIES', array( '172.30.251.1' ) );
define( 'SQF_EMBED_ORIGINS', array_values( array_filter( explode( ' ', (string) getenv( 'SQF_EMBED_ORIGINS' ) ) ) ) );

foreach ( array( 'SQF_DASHBOARD_INGEST_URL', 'SQF_INGEST_HMAC_SECRET' ) as $sqf_name ) {
	$sqf_value = getenv( $sqf_name );
	if ( false !== $sqf_value && '' !== $sqf_value ) {
		define( $sqf_name, $sqf_value );
	}
}
unset( $sqf_name, $sqf_value );
define( 'SQF_INGEST_ALLOW_HTTP', false );

if ( ! defined( 'ABSPATH' ) ) {
	define( 'ABSPATH', __DIR__ . '/' );
}
require_once ABSPATH . 'wp-settings.php';
