<?php
/**
 * WordPress-level tests for delivery to the HR dashboard: cron schedule,
 * the WordPress HTTP transport, the per-application cron event, and the
 * Tools > Application delivery page (capability and nonce checks).
 *
 * The dashboard is never contacted: WordPress's pre_http_request filter
 * answers every request. Fake data only. Run inside WordPress via WP-CLI:
 *   docker compose exec -T -u www-data wordpress wp eval-file /opt/sqf-tests/delivery.php
 */

require __DIR__ . '/lib.php';
require_once ABSPATH . 'wp-admin/includes/template.php'; // submit_button() for the page.

if ( 'local' !== wp_get_environment_type() ) {
	fwrite( STDERR, "Refusing to run: not a local WordPress.\n" );
	exit( 1 );
}

// Settings for this process only, when the site is not connected.
if ( ! defined( 'SQF_DASHBOARD_INGEST_URL' ) ) {
	t_eq( SQF_Delivery::config_error(), 'url_missing', 'an unconnected site reports delivery as not configured' );
	define( 'SQF_DASHBOARD_INGEST_URL', 'https://dashboard.example.test/api/method/recruitment_dashboard.api.ingest' );
	define( 'SQF_INGEST_HMAC_SECRET', str_repeat( 't', 40 ) ); // Fake test secret.
}

// --- Fake dashboard ------------------------------------------------------------
// Scripted answers are used in order; then `default` (null = network error).
$GLOBALS['sqf_http'] = array( 'seen' => array(), 'answers' => array(), 'default' => null );
add_filter(
	'pre_http_request',
	static function ( $pre, $args, $url ) {
		$GLOBALS['sqf_http']['seen'][] = array( 'url' => $url, 'args' => $args );
		$answer = $GLOBALS['sqf_http']['answers'] ? array_shift( $GLOBALS['sqf_http']['answers'] ) : $GLOBALS['sqf_http']['default'];
		if ( is_callable( $answer ) ) {
			$answer = $answer( $args );
		}
		return null === $answer ? new WP_Error( 'http_request_failed', 'test: no answer scripted' ) : $answer;
	},
	10,
	3
);
function http_answer( $code, $body = '' ) {
	return array( 'headers' => array(), 'body' => $body, 'response' => array( 'code' => $code, 'message' => '' ), 'cookies' => array(), 'filename' => null );
}
function confirm( $uuid, $reference, $status = 'created' ) {
	return http_answer( 200, wp_json_encode( array( 'message' => array( 'submission_uuid' => $uuid, 'reference' => $reference, 'status' => $status ) ) ) );
}

// --- Fake applications in the real (local) outbox -----------------------------
$outbox = $GLOBALS['outbox'] = new SQF_Outbox( SQF_OUTBOX_DIR, array( ABSPATH ) ); // eval-file runs in function scope.
function new_submission() {
	global $outbox;
	$now       = new DateTimeImmutable( 'now', new DateTimeZone( 'UTC' ) );
	$validated = ( new SQF_Validator( $now->setTimezone( new DateTimeZone( 'Asia/Kolkata' ) ) ) )->validate( fake_application() );
	$uploads   = new SQF_Uploads( false );
	$files     = $uploads->validate(
		array(
			'doc_cv'    => files_entry( fixture_write( 'cv.pdf', fake_pdf() ), 'My CV.pdf' ),
			'doc_photo' => files_entry( fixture_write( 'photo.jpg', fake_jpeg() ), 'photo.jpg' ),
		),
		array( 'sig_data' => fake_signature_data_url() ),
		$validated['job']
	);
	$record                 = $validated['data'];
	$record['submitted_ip'] = '192.0.2.10'; // Documentation-range address.
	$uuid   = SQF_Security::uuid4();
	$stored = $outbox->store( $uuid, 'fp-' . $uuid, $record, $files['files'], 'copy', $now );
	$uploads->cleanup();
	return array( $uuid, $stored['meta']['reference'] );
}

// =============================================================================
t_section( 'Delivery: schedule' );
$schedules = wp_get_schedules();
t_eq( $schedules[ SQF_Delivery::SCHEDULE ]['interval'] ?? null, 300, 'a 5-minute cron schedule is registered' );
t_ok( (bool) wp_next_scheduled( SQF_Delivery::CRON_HOOK ), 'the delivery run is scheduled' );
SQF_Delivery::deactivate();
t_ok( ! wp_next_scheduled( SQF_Delivery::CRON_HOOK ), 'deactivating the plugin removes the schedule' );
SQF_Delivery::ensure_scheduled();
t_ok( (bool) wp_next_scheduled( SQF_Delivery::CRON_HOOK ), 'and it is restored on the next page load' );

// =============================================================================
t_section( 'Delivery: WordPress HTTP transport' );
$GLOBALS['sqf_http']['answers'] = array( http_answer( 200, '{"message":{}}' ) );
$result = SQF_Delivery::transport( SQF_DASHBOARD_INGEST_URL, array( 'body' => 'x', 'headers' => array( 'X-Test' => '1' ), 'timeout' => 60 ) );
$seen   = end( $GLOBALS['sqf_http']['seen'] )['args'];
t_eq( $result, array( 'code' => 200, 'body' => '{"message":{}}' ), 'status code and body returned' );
t_ok( 'POST' === $seen['method'] && 0 === $seen['redirection'] && true === $seen['sslverify'] && 60 === $seen['timeout'], 'POST, no redirects followed, TLS certificate checked, 60 s timeout' );
t_ok( 0 === strpos( $seen['user-agent'], 'SequoiaApplicationForm/' . SQF_PLUGIN_VERSION ), 'own user agent, no site URL' );
$GLOBALS['sqf_http']['answers'] = array( new WP_Error( 'http_request_failed', 'cURL error 7: could not connect' ) );
t_eq( SQF_Delivery::transport( SQF_DASHBOARD_INGEST_URL, array( 'body' => 'x' ) ), array( 'error' => 'http_request_failed' ), 'network errors are reported by code only' );

// =============================================================================
t_section( 'Delivery: a new application is sent by its own cron event' );
list( $uuid, $ref ) = new_submission();
SQF_Delivery::queue( $uuid );
t_ok( (bool) wp_next_scheduled( SQF_Delivery::SINGLE_HOOK, array( $uuid ) ), 'storing an application schedules an immediate delivery' );
wp_clear_scheduled_hook( SQF_Delivery::SINGLE_HOOK, array( $uuid ) );
delete_option( SQF_Delivery::LAST_RUN );
$GLOBALS['sqf_http']['answers'] = array( confirm( $uuid, $ref ) );
do_action( SQF_Delivery::SINGLE_HOOK, $uuid ); // What WP-Cron runs.
t_ok( null === $outbox->submission_dir( $uuid ), 'cron delivered it and removed the local copy' );
t_ok( (int) get_option( SQF_Delivery::LAST_RUN ) > time() - 60, 'last delivery run time recorded (shown to administrators)' );
$seen = end( $GLOBALS['sqf_http']['seen'] );
t_eq( $seen['url'], SQF_DASHBOARD_INGEST_URL, 'sent to the URL from wp-config.php' );
t_ok( isset( $seen['args']['headers']['X-Recruitment-Signature'] ), 'request is signed' );

list( $uuid, $ref ) = new_submission();
// Older local test applications may also be waiting; all of them get the 503.
$GLOBALS['sqf_http']['default'] = http_answer( 503 );
do_action( SQF_Delivery::CRON_HOOK );
$GLOBALS['sqf_http']['default'] = null;
$meta = $outbox->find( $uuid );
t_ok( 'pending' === ( $meta['status'] ?? '' ) && 'http_503' === ( $meta['last_error'] ?? '' ) && 1 === ( $meta['attempts'] ?? 0 ), 'dashboard down: the recurring run keeps it for a retry', wp_json_encode( $meta ) );
$outbox->remove_submission( $uuid );

// =============================================================================
t_section( 'Delivery: Tools > Application delivery' );
list( $uuid, $ref ) = new_submission();
$GLOBALS['sqf_http']['answers'] = array( http_answer( 422, '{"exc_type":"IngestHTTPError"}' ) );
$mails = array();
$catch = static function ( $short, $atts ) use ( &$mails ) {
	$mails[] = $atts;
	return true; // Captured: nothing is really sent.
};
add_filter( 'pre_wp_mail', $catch, 10, 2 );
SQF_Delivery::run_one( $uuid );
remove_filter( 'pre_wp_mail', $catch, 10 );
t_eq( $outbox->find( $uuid )['status'] ?? '', 'failed', 'setup: a refused application is marked failed' );
// Review 2026-12-04: a refused application is never lost silently.
t_eq( count( $mails ), 1, 'one alert email when an application cannot be delivered' );
$mail = $mails[0] ?? array( 'to' => '', 'subject' => '', 'message' => '' );
$expected_to = defined( 'SQF_DELIVERY_ALERT_EMAIL' ) ? SQF_DELIVERY_ALERT_EMAIL : get_option( 'admin_email' );
t_eq( $mail['to'], $expected_to, 'sent to the alert address (or the site administrator)' );
t_ok( false !== strpos( $mail['subject'], $ref ) && false !== strpos( $mail['message'], 'http_422' ) && false !== strpos( $mail['message'], 'Tools > Application delivery' ), 'the alert names the reference, the reason and where to resend it' );
$mail_leaks = array();
foreach ( array( 'Testkumari', 'asha.test@', '9876543210', '122001', 'Fake Street', '1994-05-17', SQF_INGEST_HMAC_SECRET ) as $pii ) {
	if ( false !== stripos( $mail['subject'] . $mail['message'], $pii ) ) {
		$mail_leaks[] = SQF_INGEST_HMAC_SECRET === $pii ? '(secret)' : $pii;
	}
}
t_ok( array() === $mail_leaks, 'the alert contains no applicant data and never the secret', implode( ', ', $mail_leaks ) );

wp_set_current_user( 0 );
t_eq( SQF_Delivery::process_action( array( 'task' => 'deliver_now', '_wpnonce' => wp_create_nonce( 'sqf_deliver_now' ) ) ), 'forbidden', 'logged-out visitors cannot run deliveries' );
$subscriber = wp_insert_user( array( 'user_login' => 'sqf-test-sub-' . wp_generate_password( 6, false ), 'user_pass' => wp_generate_password( 32 ), 'role' => 'subscriber' ) );
wp_set_current_user( $subscriber );
t_eq( SQF_Delivery::process_action( array( 'task' => 'resend', 'uuid' => $uuid, '_wpnonce' => wp_create_nonce( 'sqf_resend_' . $uuid ) ) ), 'forbidden', 'a subscriber cannot resend (needs manage_options)' );
ob_start();
SQF_Delivery::admin_notices();
t_eq( ob_get_clean(), '', 'non-administrators see no delivery notices' );

$admins = get_users( array( 'role' => 'administrator', 'number' => 1, 'fields' => 'ID' ) );
wp_set_current_user( (int) $admins[0] );
t_eq( SQF_Delivery::process_action( array( 'task' => 'resend', 'uuid' => $uuid, '_wpnonce' => 'bad' ) ), 'bad_nonce', 'a forged request (bad nonce) is refused' );
t_eq( SQF_Delivery::process_action( array( 'task' => 'resend', 'uuid' => $uuid, '_wpnonce' => wp_create_nonce( 'sqf_deliver_now' ) ) ), 'bad_nonce', 'a nonce for another action is refused' );
t_eq( SQF_Delivery::process_action( array( 'task' => 'resend', 'uuid' => '../../etc', '_wpnonce' => wp_create_nonce( 'sqf_resend_../../etc' ) ) ), 'bad_request', 'a path-like UUID is refused' );
t_eq( SQF_Delivery::process_action( array( 'task' => 'drop_tables', '_wpnonce' => wp_create_nonce( 'sqf_deliver_now' ) ) ), 'bad_request', 'unknown tasks are refused' );

ob_start();
SQF_Delivery::admin_notices();
$notices = ob_get_clean();
t_ok( false !== strpos( $notices, 'could not be delivered' ) && false !== strpos( $notices, 'page=sqf-delivery' ), 'administrators are told about failed deliveries, with a link' );
ob_start();
SQF_Delivery::render_page();
$page = ob_get_clean();
t_ok( false !== strpos( $page, $ref ) && false !== strpos( $page, 'Failed' ) && false !== strpos( $page, 'http_422' ), 'the page lists the failed application by reference, status and error code' );
t_ok( false !== strpos( $page, 'dashboard.example.test' ) || defined( 'SQF_INGEST_ALLOW_HTTP' ), 'the page shows the dashboard host' );
$leaks = array();
foreach ( array( 'Testkumari', 'example.test"', '9876543210', '122001', 'Fake Street', SQF_INGEST_HMAC_SECRET ) as $pii ) {
	if ( false !== stripos( $page . $notices, $pii ) ) {
		$leaks[] = SQF_INGEST_HMAC_SECRET === $pii ? '(secret)' : $pii;
	}
}
t_ok( array() === $leaks, 'the page shows no applicant data and never the secret', implode( ', ', $leaks ) );
t_ok( false !== strpos( $page, 'name="_wpnonce"' ) && false !== strpos( $page, 'value="sqf_delivery"' ), 'page forms carry a nonce' );

$GLOBALS['sqf_http']['answers'] = array( confirm( $uuid, $ref, 'created' ) );
t_eq( SQF_Delivery::process_action( array( 'task' => 'resend', 'uuid' => $uuid, '_wpnonce' => wp_create_nonce( 'sqf_resend_' . $uuid ) ) ), 'resend_delivered', 'an administrator can resend a failed application' );
t_ok( null === $outbox->submission_dir( $uuid ), 'resent application removed after confirmation' );
t_eq( SQF_Delivery::process_action( array( 'task' => 'deliver_now', '_wpnonce' => wp_create_nonce( 'sqf_deliver_now' ) ) ), 'deliver_now_done', '"Deliver due applications now" runs' );

wp_set_current_user( 0 );
require_once ABSPATH . 'wp-admin/includes/user.php';
wp_delete_user( $subscriber );

// =============================================================================
t_section( 'Delivery: logs' );
$log = is_file( WP_DEBUG_LOG ) ? (string) file_get_contents( WP_DEBUG_LOG ) : '';
t_ok( false !== strpos( $log, 'event=delivered' ) && false !== strpos( $log, 'event=delivery_failed' ), 'delivery events are in the debug log' );
foreach ( array( 'Testkumari', 'example.test', '9876543210', '122001', 'Fake Street', '1994-05-17', SQF_INGEST_HMAC_SECRET ) as $pii ) {
	t_ok( false === stripos( $log, $pii ), 'debug log contains no applicant data or secret: ' . ( SQF_INGEST_HMAC_SECRET === $pii ? '(secret)' : $pii ) );
}

t_finish();
