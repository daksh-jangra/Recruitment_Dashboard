<?php
/**
 * WordPress wiring for delivery to the HR dashboard: cron, the
 * Tools > Application delivery page, admin notices and the HTTP transport.
 *
 * Settings come from wp-config.php constants (never the database):
 *   SQF_DASHBOARD_INGEST_URL  https://…/api/method/recruitment_dashboard.api.ingest
 *   SQF_INGEST_HMAC_SECRET    at least 32 bytes; same value as the dashboard
 *   SQF_INGEST_ALLOW_HTTP     true only for a local test stack
 *
 * Scheduling: a recurring event every 5 minutes delivers everything that is
 * due, and each new application gets a one-off event so it is sent within
 * moments. With DISABLE_WP_CRON, a real cron job runs
 * `wp cron event run --due-now` instead (see the plugin README).
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Delivery {

	const CRON_HOOK   = 'sqf_deliver_outbox';
	const SINGLE_HOOK = 'sqf_deliver_submission';
	const SCHEDULE    = 'sqf_every_five_minutes';
	const LAST_RUN    = 'sqf_delivery_last_run';
	const PAGE        = 'sqf-delivery';
	const CAPABILITY  = 'manage_options';

	public static function init() {
		add_filter( 'cron_schedules', array( __CLASS__, 'cron_schedules' ) ); // phpcs:ignore WordPress.WP.CronInterval
		add_action( self::CRON_HOOK, array( __CLASS__, 'run_due' ) );
		add_action( self::SINGLE_HOOK, array( __CLASS__, 'run_one' ) );
		add_action( 'init', array( __CLASS__, 'ensure_scheduled' ) );
		add_action( 'admin_menu', array( __CLASS__, 'admin_menu' ) );
		add_action( 'admin_post_sqf_delivery', array( __CLASS__, 'handle_admin_post' ) );
		add_action( 'admin_notices', array( __CLASS__, 'admin_notices' ) );
	}

	public static function cron_schedules( $schedules ) {
		$schedules[ self::SCHEDULE ] = array(
			'interval' => 300,
			'display'  => 'Every 5 minutes (application delivery)',
		);
		return $schedules;
	}

	public static function ensure_scheduled() {
		if ( ! wp_next_scheduled( self::CRON_HOOK ) ) {
			wp_schedule_event( time() + 60, self::SCHEDULE, self::CRON_HOOK );
		}
	}

	public static function deactivate() {
		wp_clear_scheduled_hook( self::CRON_HOOK );
		wp_unschedule_hook( self::SINGLE_HOOK );
	}

	/** Called after a new application is stored: send it within moments. */
	public static function queue( $uuid ) {
		if ( SQF_Security::is_uuid4( $uuid ) && null === self::config_error() ) {
			wp_schedule_single_event( time(), self::SINGLE_HOOK, array( $uuid ) );
		}
	}

	// ------------------------------------------------------------------------
	// Settings and sender
	// ------------------------------------------------------------------------

	public static function url() {
		return defined( 'SQF_DASHBOARD_INGEST_URL' ) ? (string) SQF_DASHBOARD_INGEST_URL : '';
	}

	private static function secret() {
		return defined( 'SQF_INGEST_HMAC_SECRET' ) ? (string) SQF_INGEST_HMAC_SECRET : '';
	}

	public static function config_error() {
		return SQF_Sender::config_error( self::url(), self::secret(), defined( 'SQF_INGEST_ALLOW_HTTP' ) && true === SQF_INGEST_ALLOW_HTTP );
	}

	/** @throws SQF_Outbox_Exception When the outbox is not usable. */
	private static function outbox() {
		return new SQF_Outbox(
			defined( 'SQF_OUTBOX_DIR' ) ? SQF_OUTBOX_DIR : '',
			array( ABSPATH, isset( $_SERVER['DOCUMENT_ROOT'] ) ? (string) $_SERVER['DOCUMENT_ROOT'] : '' )
		);
	}

	/** @return SQF_Sender|null Null when delivery is not configured. */
	public static function sender() {
		if ( null !== self::config_error() ) {
			return null;
		}
		return ( new SQF_Sender( self::outbox(), self::url(), self::secret(), array( __CLASS__, 'transport' ) ) )
			->on_failed( array( __CLASS__, 'alert_failed' ) );
	}

	/**
	 * Emails a short alert when an application cannot be delivered, so it is
	 * never lost silently (review 2026-12-04). Reference and reason code
	 * only: no applicant details. Sent to SQF_DELIVERY_ALERT_EMAIL (set in
	 * wp-config.php; for example the HR team's address), or else to the
	 * site's administration email address.
	 */
	public static function alert_failed( $reference, $reason ) {
		$to = defined( 'SQF_DELIVERY_ALERT_EMAIL' ) && is_email( SQF_DELIVERY_ALERT_EMAIL )
			? SQF_DELIVERY_ALERT_EMAIL
			: get_option( 'admin_email' );
		if ( ! is_email( $to ) ) {
			return;
		}
		$reference = preg_replace( '/[^A-Z0-9-]/', '', strtoupper( (string) $reference ) );
		$reason    = preg_replace( '/[^a-z0-9_]/', '', strtolower( (string) $reason ) );
		$subject   = sprintf( 'Application %s could not be delivered to the HR dashboard', $reference );
		$body      = implode(
			"\n\n",
			array(
				sprintf( 'The job application with reference %s was received on the website, but it could not be delivered to the HR dashboard (reason code: %s).', $reference, $reason ),
				sprintf( 'The application is kept on the website for %d days, then deleted automatically. A website administrator can see it under Tools > Application delivery, send it again once the cause is fixed, or delete it.', SQF_Sender::FAILED_KEEP_DAYS ),
				'For privacy, this email contains no applicant details.',
			)
		);
		wp_mail( $to, $subject, $body );
	}

	/**
	 * The real HTTP call (WordPress HTTP API). Never follows redirects, so a
	 * signed application cannot be forwarded somewhere else.
	 */
	public static function transport( $url, array $args ) {
		$response = wp_remote_post(
			$url,
			array_merge(
				$args,
				array(
					'redirection' => 0,
					'sslverify'   => true,
					'user-agent'  => 'SequoiaApplicationForm/' . SQF_PLUGIN_VERSION,
				)
			)
		);
		if ( is_wp_error( $response ) ) {
			return array( 'error' => $response->get_error_code() );
		}
		return array(
			'code' => (int) wp_remote_retrieve_response_code( $response ),
			'body' => (string) wp_remote_retrieve_body( $response ),
		);
	}

	// ------------------------------------------------------------------------
	// Cron
	// ------------------------------------------------------------------------

	public static function run_due() {
		self::run(
			static function ( SQF_Sender $sender ) {
				$sender->deliver_due( time() );
			}
		);
	}

	public static function run_one( $uuid ) {
		self::run(
			static function ( SQF_Sender $sender ) use ( $uuid ) {
				$sender->deliver( (string) $uuid, time() );
			}
		);
	}

	private static function run( callable $work ) {
		update_option( self::LAST_RUN, time(), false );
		try {
			$sender = self::sender();
		} catch ( SQF_Outbox_Exception $e ) {
			SQF_Security::log( 'delivery_skipped', array( 'code' => $e->getMessage() ) );
			return;
		}
		if ( ! $sender ) {
			return; // Not configured: applications wait safely in the outbox.
		}
		wp_raise_memory_limit( 'sqf_delivery' ); // Up to 20 MB of files per request.
		$work( $sender );
	}

	// ------------------------------------------------------------------------
	// Admin page: Tools > Application delivery
	// ------------------------------------------------------------------------

	public static function admin_menu() {
		add_management_page( 'Application delivery', 'Application delivery', self::CAPABILITY, self::PAGE, array( __CLASS__, 'render_page' ) );
	}

	/**
	 * Runs an admin action. Separate from the redirect so it can be tested.
	 *
	 * @param array $request Unslashed $_POST.
	 * @return string Result code shown on the page.
	 */
	public static function process_action( array $request ) {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			return 'forbidden';
		}
		$task = isset( $request['task'] ) && is_string( $request['task'] ) ? $request['task'] : '';
		$uuid = isset( $request['uuid'] ) && is_string( $request['uuid'] ) ? $request['uuid'] : '';
		$per_item     = in_array( $task, array( 'resend', 'delete' ), true );
		$nonce_action = $per_item ? 'sqf_' . $task . '_' . $uuid : 'sqf_deliver_now';
		if ( ! in_array( $task, array( 'resend', 'delete', 'deliver_now' ), true ) || ( $per_item && ! SQF_Security::is_uuid4( $uuid ) ) ) {
			return 'bad_request';
		}
		if ( ! isset( $request['_wpnonce'] ) || ! wp_verify_nonce( (string) $request['_wpnonce'], $nonce_action ) ) {
			return 'bad_nonce';
		}
		try {
			$sender = self::sender();
		} catch ( SQF_Outbox_Exception $e ) {
			return 'outbox_unavailable';
		}
		if ( ! $sender ) {
			return 'not_configured';
		}
		if ( 'delete' === $task ) {
			return 'delete_' . $sender->delete_failed( $uuid );
		}
		wp_raise_memory_limit( 'sqf_delivery' );
		if ( 'resend' === $task ) {
			return 'resend_' . $sender->resend( $uuid, time() );
		}
		update_option( self::LAST_RUN, time(), false );
		$sender->deliver_due( time() );
		return 'deliver_now_done';
	}

	public static function handle_admin_post() {
		$result = self::process_action( wp_unslash( $_POST ) ); // phpcs:ignore WordPress.Security.NonceVerification -- verified in process_action().
		if ( 'forbidden' === $result || 'bad_nonce' === $result ) {
			wp_die( 'You are not allowed to do this.', 403 );
		}
		wp_safe_redirect( add_query_arg( array( 'page' => self::PAGE, 'sqf_result' => $result ), admin_url( 'tools.php' ) ) );
		exit;
	}

	/** @return array<int, array<string, mixed>> meta.json of each stored application (no applicant data). */
	public static function rows() {
		try {
			$outbox = self::outbox();
		} catch ( SQF_Outbox_Exception $e ) {
			return array();
		}
		$rows = array();
		foreach ( $outbox->uuids() as $uuid ) {
			$meta = $outbox->find( $uuid );
			if ( $meta ) {
				$rows[] = $meta;
			}
		}
		return $rows;
	}

	public static function failed_count() {
		$count = 0;
		foreach ( self::rows() as $meta ) {
			$count += ( isset( $meta['status'] ) && 'failed' === $meta['status'] ) ? 1 : 0;
		}
		return $count;
	}

	private static function result_message( $code ) {
		$messages = array(
			'deliver_now_done'  => 'Delivery run finished. See the table for each application.',
			'resend_delivered'  => 'Delivered. The application is now in the HR dashboard.',
			'resend_retry'      => 'Not delivered yet; it will be retried automatically.',
			'resend_failed'     => 'The dashboard refused the application. See the error code.',
			'resend_locked'     => 'A delivery of this application is already running. Try again in a minute.',
			'resend_missing'    => 'That application is no longer in the outbox (it may already be delivered).',
			'delete_deleted'    => 'Deleted. The application and its files are gone from the website.',
			'delete_not_failed' => 'Only failed applications can be deleted here. This one is still being delivered.',
			'delete_locked'     => 'A delivery of this application is running. Try again in a minute.',
			'delete_missing'    => 'That application is no longer in the outbox.',
			'not_configured'    => 'Delivery is not configured (see below).',
			'outbox_unavailable'=> 'The private outbox is not usable.',
			'bad_request'       => 'Unknown action.',
		);
		return isset( $messages[ $code ] ) ? $messages[ $code ] : 'Done.';
	}

	private static function time_text( $timestamp ) {
		return $timestamp ? wp_date( 'Y-m-d H:i', (int) $timestamp ) : '-';
	}

	public static function render_page() {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			wp_die( 'You are not allowed to view this page.', 403 );
		}
		$error = self::config_error();
		$host  = wp_parse_url( self::url(), PHP_URL_HOST );
		$rows  = self::rows();
		echo '<div class="wrap"><h1>Application delivery</h1>';

		if ( isset( $_GET['sqf_result'] ) ) { // phpcs:ignore WordPress.Security.NonceVerification -- display only.
			$code = sanitize_key( wp_unslash( $_GET['sqf_result'] ) ); // phpcs:ignore WordPress.Security.NonceVerification
			echo '<div class="notice notice-info"><p>' . esc_html( self::result_message( $code ) ) . ' <code>' . esc_html( $code ) . '</code></p></div>';
		}

		echo '<p>Accepted applications wait in the private outbox until the HR dashboard confirms it has them; then the local copy and its files are deleted. Applicant details are never shown here.</p>';
		echo '<p>Failed applications are deleted automatically ' . (int) SQF_Sender::FAILED_KEEP_DAYS . ' days after they failed, or straight away with <strong>Delete</strong>.</p>';
		echo '<table class="widefat striped" style="max-width:48em"><tbody>';
		echo '<tr><th>Dashboard</th><td>' . ( $error ? '<strong>Not configured</strong> (<code>' . esc_html( $error ) . '</code>)' : esc_html( (string) $host ) ) . '</td></tr>';
		echo '<tr><th>Scheduler</th><td>' . ( defined( 'DISABLE_WP_CRON' ) && DISABLE_WP_CRON ? 'Real cron (DISABLE_WP_CRON is set)' : 'WP-Cron (runs on site visits; real cron recommended)' ) . '</td></tr>';
		echo '<tr><th>Last delivery run</th><td>' . esc_html( self::time_text( get_option( self::LAST_RUN ) ) ) . '</td></tr>';
		echo '<tr><th>Next scheduled run</th><td>' . esc_html( self::time_text( wp_next_scheduled( self::CRON_HOOK ) ) ) . '</td></tr>';
		echo '</tbody></table>';

		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="margin:1em 0">';
		echo '<input type="hidden" name="action" value="sqf_delivery"><input type="hidden" name="task" value="deliver_now">';
		wp_nonce_field( 'sqf_deliver_now' );
		submit_button( 'Deliver due applications now', 'secondary', 'submit', false );
		echo '</form>';

		echo '<h2>Waiting in the outbox (' . count( $rows ) . ')</h2>';
		if ( ! $rows ) {
			echo '<p>None. Every accepted application has been delivered.</p></div>';
			return;
		}
		echo '<table class="widefat striped"><thead><tr><th>Reference</th><th>Post</th><th>Submitted</th><th>Status</th><th>Attempts</th><th>Next attempt</th><th>Last error</th><th>Deleted on</th><th></th></tr></thead><tbody>';
		foreach ( $rows as $meta ) {
			$uuid   = (string) $meta['submission_uuid'];
			$status = isset( $meta['status'] ) ? (string) $meta['status'] : 'pending';
			echo '<tr><td><code>' . esc_html( (string) $meta['reference'] ) . '</code></td>';
			echo '<td>' . esc_html( (string) ( $meta['job_title'] ?? '' ) ) . '</td>';
			echo '<td>' . esc_html( self::time_text( strtotime( (string) $meta['submitted_at'] ) ) ) . '</td>';
			echo '<td>' . ( 'failed' === $status ? '<strong>Failed</strong>' : 'Pending' ) . '</td>';
			echo '<td>' . (int) ( $meta['attempts'] ?? 0 ) . '</td>';
			echo '<td>' . esc_html( 'failed' === $status ? '-' : self::time_text( $meta['next_attempt_at'] ?? 0 ) ) . '</td>';
			echo '<td><code>' . esc_html( (string) ( $meta['last_error'] ?? '' ) ) . '</code></td>';
			echo '<td>' . esc_html( 'failed' === $status ? wp_date( 'Y-m-d', SQF_Sender::purge_at( $meta ) ) : '-' ) . '</td><td>';
			echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '">';
			echo '<input type="hidden" name="action" value="sqf_delivery"><input type="hidden" name="task" value="resend">';
			echo '<input type="hidden" name="uuid" value="' . esc_attr( $uuid ) . '">';
			wp_nonce_field( 'sqf_resend_' . $uuid );
			submit_button( 'Resend now', 'small', 'submit', false );
			echo '</form>';
			if ( 'failed' === $status ) {
				echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="margin-top:4px" onsubmit="return confirm(\'Delete this application and its files from the website? This cannot be undone.\');">';
				echo '<input type="hidden" name="action" value="sqf_delivery"><input type="hidden" name="task" value="delete">';
				echo '<input type="hidden" name="uuid" value="' . esc_attr( $uuid ) . '">';
				wp_nonce_field( 'sqf_delete_' . $uuid );
				submit_button( 'Delete', 'small delete', 'submit', false );
				echo '</form>';
			}
			echo '</td></tr>';
		}
		echo '</tbody></table></div>';
	}

	public static function admin_notices() {
		if ( ! current_user_can( self::CAPABILITY ) ) {
			return;
		}
		$link   = esc_url( admin_url( 'tools.php?page=' . self::PAGE ) );
		$failed = self::failed_count();
		if ( $failed ) {
			echo '<div class="notice notice-error"><p><strong>Sequoia Application Form:</strong> ' . (int) $failed . ' application(s) could not be delivered to the HR dashboard. <a href="' . $link . '">Review and resend</a>.</p></div>'; // phpcs:ignore WordPress.Security.EscapeOutput -- $link escaped above.
		}
		$error = self::config_error();
		// Not set up at all is normal before go-live; say so once something waits.
		if ( $error && ( 'url_missing' !== $error || self::rows() ) ) {
			echo '<div class="notice notice-warning"><p><strong>Sequoia Application Form:</strong> delivery to the HR dashboard is misconfigured (<code>' . esc_html( $error ) . '</code>). Applications are kept safely in the outbox until it is fixed.</p></div>';
		}
	}
}
