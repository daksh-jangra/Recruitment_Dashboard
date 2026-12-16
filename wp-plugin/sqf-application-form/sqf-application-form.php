<?php
/**
 * Plugin Name: Sequoia Application Form
 * Description: One application form for all Careers posts. Validates applications on the server, stores accepted ones in a private outbox and delivers them to the HR dashboard. Use the shortcode [sqf_application_form].
 * Version: 0.6.2
 * Requires at least: 6.8
 * Requires PHP: 8.0
 * Author: Sequoia Fitness and Sports Technology
 * License: Proprietary
 */

defined( 'ABSPATH' ) || exit;

define( 'SQF_PLUGIN_VERSION', '0.6.2' );
define( 'SQF_PLUGIN_FILE', __FILE__ );

require_once __DIR__ . '/includes/class-sqf-config.php';
require_once __DIR__ . '/includes/class-sqf-security.php';
require_once __DIR__ . '/includes/class-sqf-rate-limit.php';
require_once __DIR__ . '/includes/class-sqf-validator.php';
require_once __DIR__ . '/includes/class-sqf-uploads.php';
require_once __DIR__ . '/includes/class-sqf-outbox.php';
require_once __DIR__ . '/includes/class-sqf-sender.php';
require_once __DIR__ . '/includes/class-sqf-delivery.php';
require_once __DIR__ . '/includes/class-sqf-form.php';

SQF_Form::init();
SQF_Delivery::init();
register_deactivation_hook( __FILE__, array( 'SQF_Delivery', 'deactivate' ) );

/**
 * Warn administrators when the private outbox is not configured. The form
 * refuses to accept applications (error X-ERR-SERVER) until it is.
 */
add_action(
	'admin_notices',
	static function () {
		if ( ! current_user_can( 'manage_options' ) ) {
			return;
		}
		$dir = defined( 'SQF_OUTBOX_DIR' ) ? SQF_OUTBOX_DIR : '';
		try {
			new SQF_Outbox( $dir, array( ABSPATH ) );
		} catch ( SQF_Outbox_Exception $e ) {
			echo '<div class="notice notice-error"><p><strong>Sequoia Application Form:</strong> the private outbox is not usable (' . esc_html( $e->getMessage() ) . '). Define <code>SQF_OUTBOX_DIR</code> in wp-config.php as a directory outside the web root that the web server can write to.</p></div>';
		}
	}
);
