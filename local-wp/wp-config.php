<?php
/**
 * Local development configuration only. Never deploy this file.
 *
 * Every secret and setting comes from environment variables that Docker
 * Compose fills from local-wp/.env (gitignored). Nothing secret is stored here.
 */

function sqf_local_env( $name ) {
	$value = getenv( $name );
	if ( false === $value || '' === $value ) {
		error_log( 'wp-config: missing environment variable ' . $name );
		http_response_code( 500 );
		exit( "Local configuration error. See the container log.\n" );
	}
	return $value;
}

define( 'DB_NAME', sqf_local_env( 'DB_NAME' ) );
define( 'DB_USER', sqf_local_env( 'DB_USER' ) );
define( 'DB_PASSWORD', sqf_local_env( 'DB_PASSWORD' ) );
define( 'DB_HOST', 'db' );
define( 'DB_CHARSET', 'utf8mb4' );
define( 'DB_COLLATE', '' );

define( 'AUTH_KEY', sqf_local_env( 'WP_AUTH_KEY' ) );
define( 'SECURE_AUTH_KEY', sqf_local_env( 'WP_SECURE_AUTH_KEY' ) );
define( 'LOGGED_IN_KEY', sqf_local_env( 'WP_LOGGED_IN_KEY' ) );
define( 'NONCE_KEY', sqf_local_env( 'WP_NONCE_KEY' ) );
define( 'AUTH_SALT', sqf_local_env( 'WP_AUTH_SALT' ) );
define( 'SECURE_AUTH_SALT', sqf_local_env( 'WP_SECURE_AUTH_SALT' ) );
define( 'LOGGED_IN_SALT', sqf_local_env( 'WP_LOGGED_IN_SALT' ) );
define( 'NONCE_SALT', sqf_local_env( 'WP_NONCE_SALT' ) );

$table_prefix = 'wp_';

define( 'WP_HOME', sqf_local_env( 'WP_HOME' ) );
define( 'WP_SITEURL', sqf_local_env( 'WP_HOME' ) );
define( 'WP_ENVIRONMENT_TYPE', 'local' );

// Debug output goes to a log outside the web root, never to the page.
define( 'WP_DEBUG', true );
define( 'WP_DEBUG_LOG', '/var/log/wordpress/debug.log' );
define( 'WP_DEBUG_DISPLAY', false );

// Keep the pinned versions fixed and the admin file editor off.
define( 'AUTOMATIC_UPDATER_DISABLED', true );
define( 'WP_AUTO_UPDATE_CORE', false );
define( 'DISALLOW_FILE_EDIT', true );

// Private outbox for accepted applications (outside the web root). Used from
// checkpoint 3 onward.
define( 'SQF_OUTBOX_DIR', '/var/sqf-outbox' );

if ( ! defined( 'ABSPATH' ) ) {
	define( 'ABSPATH', __DIR__ . '/' );
}

require_once ABSPATH . 'wp-settings.php';
