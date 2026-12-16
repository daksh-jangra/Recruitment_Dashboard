<?php
/**
 * WordPress integration: request handling and form rendering.
 *
 * The form posts back to its own page (?sqf_submit=1). The request is handled
 * on `template_redirect`, before any output:
 *   - errors: the page renders again with messages and typed values, in the
 *     same request (nothing about a failed attempt is stored);
 *   - success: the submission is written to the outbox and the browser is
 *     redirected to a confirmation URL (Post/Redirect/Get).
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Form {

	const SHORTCODE = 'sqf_application_form';

	/** @var array<string, mixed> */
	private static $state = array(
		'errors'    => array(),
		'values'    => array(),
		'token'     => null,
		'submitted' => false,
	);

	public static function init() {
		add_shortcode( self::SHORTCODE, array( __CLASS__, 'shortcode' ) );
		add_action( 'template_redirect', array( __CLASS__, 'handle_request' ) );
		add_action( 'template_redirect', array( __CLASS__, 'render_embedded' ), 20 );
		add_action( 'wp_enqueue_scripts', array( __CLASS__, 'enqueue_assets' ) );
		add_filter( 'document_title_parts', array( __CLASS__, 'title_parts' ) );
		add_filter( 'document_title_separator', array( __CLASS__, 'title_separator' ) );
	}

	/**
	 * A plain "-" between the title parts on the form page (no long dash;
	 * 2026-12-07). Written as an entity because WordPress "prettifies" a
	 * spaced "-" in the title (wptexturize on document_title) into a long dash.
	 */
	public static function title_separator( $sep ) {
		return self::page_has_form() ? '&#45;' : $sep;
	}

	/**
	 * Starts the browser tab title with the outcome, which screen readers
	 * announce first when the page loads. TODO(verify) Divi 4.0.4 builds its
	 * title with wp_get_document_title() (theme support 'title-tag').
	 */
	public static function title_parts( $parts ) {
		if ( ! is_array( $parts ) || ! isset( $parts['title'] ) || ! self::page_has_form() ) {
			return $parts;
		}
		if ( self::$state['errors'] ) {
			$parts['title'] = 'Error: ' . $parts['title'];
		} elseif ( isset( $_GET['sqf_done'] ) && ! self::$state['submitted'] ) { // phpcs:ignore WordPress.Security.NonceVerification
			$token          = (string) wp_unslash( $_GET['sqf_done'] ); // phpcs:ignore WordPress.Security.NonceVerification
			$valid          = preg_match( '/^[0-9a-f]{32}$/', $token ) && is_array( get_transient( 'sqf_done_' . $token ) );
			$parts['title'] = ( $valid ? 'Application submitted: ' : 'Confirmation expired: ' ) . $parts['title'];
		}
		return $parts;
	}

	private static function page_has_form() {
		if ( ! is_singular() ) {
			return false;
		}
		$post = get_post();
		return $post && has_shortcode( $post->post_content, self::SHORTCODE );
	}

	public static function enqueue_assets() {
		if ( ! self::page_has_form() ) {
			return;
		}
		wp_enqueue_style( 'sqf-form', plugins_url( 'assets/sqf-form.css', SQF_PLUGIN_FILE ), array(), SQF_PLUGIN_VERSION );
		wp_enqueue_script( 'sqf-form', plugins_url( 'assets/sqf-form.js', SQF_PLUGIN_FILE ), array(), SQF_PLUGIN_VERSION, array( 'in_footer' => true ) );
		if ( self::embed_origins() ) {
			// Inside the careers page: its Barlow fonts and look (2026-12-16).
			wp_enqueue_style( 'sqf-embed-fonts', 'https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Barlow:wght@400;500;600&display=swap', array(), null );
			wp_enqueue_style( 'sqf-embed', plugins_url( 'assets/sqf-embed.css', SQF_PLUGIN_FILE ), array( 'sqf-form' ), SQF_PLUGIN_VERSION );
		}
	}

	private static function token_key() {
		return wp_salt( 'nonce' ) . '|sqf-application-form';
	}

	private static function now_utc() {
		return new DateTimeImmutable( 'now', new DateTimeZone( 'UTC' ) );
	}

	private static function trusted_proxies() {
		return ( defined( 'SQF_TRUSTED_PROXIES' ) && is_array( SQF_TRUSTED_PROXIES ) ) ? SQF_TRUSTED_PROXIES : array();
	}

	// ------------------------------------------------------------------------
	// Request handling
	// ------------------------------------------------------------------------

	/**
	 * Headers for pages that show the form (hardening review 2026-12-07):
	 * no other website may show the form inside its own page (clickjacking),
	 * and browsers must not guess file types.
	 */
	public static function protective_headers() {
		if ( headers_sent() ) {
			return;
		}
		$origins = self::embed_origins();
		if ( $origins ) {
			// Embedded in the company careers page (2026-12-16): only these
			// exact https origins may show the form. X-Frame-Options cannot
			// list origins, so it is left out; frame-ancestors replaces it.
			header( "Content-Security-Policy: frame-ancestors 'self' " . implode( ' ', $origins ) );
		} else {
			header( 'X-Frame-Options: SAMEORIGIN' );
			header( "Content-Security-Policy: frame-ancestors 'self'" );
		}
		header( 'X-Content-Type-Options: nosniff' );
	}

	/**
	 * Origins allowed to show the form inside their page (SQF_EMBED_ORIGINS in
	 * wp-config.php), for example array( 'https://seqfast.com' ). Only exact
	 * https origins are kept; anything else is ignored. Empty = no embedding.
	 */
	public static function embed_origins() {
		if ( ! defined( 'SQF_EMBED_ORIGINS' ) || ! is_array( SQF_EMBED_ORIGINS ) ) {
			return array();
		}
		$ok = array();
		foreach ( SQF_EMBED_ORIGINS as $origin ) {
			if ( is_string( $origin ) && preg_match( '#^https://[a-z0-9.-]+(:[0-9]{1,5})?$#', $origin ) ) {
				$ok[] = $origin;
			}
		}
		return $ok;
	}

	/**
	 * With embedding on, the form page is sent on its own, without the theme's
	 * header, menu and footer, so it fits inside the careers page. Runs after
	 * handle_request(), which has already redirected after a good submission.
	 */
	public static function render_embedded() {
		if ( ! self::embed_origins() || ! self::page_has_form() ) {
			return;
		}
		$html = self::shortcode();
		?><!DOCTYPE html>
<html <?php language_attributes(); ?>>
<head>
<meta charset="<?php bloginfo( 'charset' ); ?>">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<?php wp_head(); ?>
<style>html,body{margin:0;background:transparent}body.sqf-embedded{padding:4px 2px 24px}</style>
</head>
<body class="sqf-embedded">
<?php echo $html; // phpcs:ignore WordPress.Security.EscapeOutput -- built and escaped by render_form() / render_confirmation(). ?>
<?php wp_footer(); ?>
</body>
</html>
<?php
		exit;
	}

	public static function handle_request() {
		$method = isset( $_SERVER['REQUEST_METHOD'] ) ? strtoupper( (string) $_SERVER['REQUEST_METHOD'] ) : 'GET';
		if ( 'POST' !== $method || ! isset( $_GET['sqf_submit'] ) || ! self::page_has_form() ) { // phpcs:ignore WordPress.Security.NonceVerification
			if ( self::page_has_form() ) {
				nocache_headers(); // Each visitor needs their own form token.
				self::protective_headers();
			}
			return;
		}
		nocache_headers();
		self::protective_headers();
		self::$state['submitted'] = true;

		// PHP discards the whole body when it exceeds post_max_size.
		$length = isset( $_SERVER['CONTENT_LENGTH'] ) ? (int) $_SERVER['CONTENT_LENGTH'] : 0;
		if ( empty( $_POST ) && empty( $_FILES ) && $length > 0 ) { // phpcs:ignore WordPress.Security.NonceVerification
			self::$state['errors'] = array( 'sqf-documents' => SQF_Uploads::total_message() );
			SQF_Security::log( 'rejected', array( 'code' => 'post_too_large' ) );
			return;
		}

		$post                  = wp_unslash( $_POST ); // phpcs:ignore WordPress.Security.NonceVerification -- signed token below.
		self::$state['values'] = is_array( $post ) ? $post : array();

		// Honeypot: pretend success, store nothing.
		if ( ! empty( $post['website'] ) ) {
			SQF_Security::log( 'rejected', array( 'code' => 'honeypot' ) );
			self::redirect_done( 'ok' );
		}

		$now   = time();
		$check = SQF_Security::verify_token( isset( $post['sqf_token'] ) ? $post['sqf_token'] : '', self::token_key(), $now, SQF_Config::TOKEN_LIFETIME );
		if ( ! $check['ok'] ) {
			self::$state['errors'] = array( 'sqf-form' => 'This form has expired. Check your details, re-select your files and submit again.' );
			SQF_Security::log( 'rejected', array( 'code' => 'token_' . $check['reason'] ) );
			return;
		}
		$uuid = $check['uuid'];
		self::$state['token'] = $post['sqf_token']; // Re-use the same token (same UUID) on re-render.

		$ip = SQF_Security::client_ip( $_SERVER, self::trusted_proxies() );
		if ( null === $ip ) {
			self::server_error( 'no_client_ip', $uuid );
			return;
		}
		if ( ! SQF_Rate_Limit::begin( $ip, self::token_key(), $now ) ) {
			self::$state['errors'] = array( 'sqf-form' => 'Too many attempts. Please wait an hour and try again.' );
			SQF_Security::log( 'rejected', array( 'code' => 'rate_limited', 'uuid' => $uuid ) );
			return;
		}
		$kept = false;
		try {
			$kept = self::accept( $uuid, $ip );
		} finally {
			if ( ! $kept ) {
				SQF_Rate_Limit::release( $ip, self::token_key(), time() );
			}
		}
	}

	/**
	 * Checks and stores one application. Returns false if it was not stored
	 * (so its rate-limit slot is given back); on success it redirects and exits.
	 */
	private static function accept( $uuid, $ip ) {
		$now_utc   = self::now_utc();
		$validator = new SQF_Validator( $now_utc->setTimezone( new DateTimeZone( SQF_Config::TIMEZONE ) ) );
		$result    = $validator->validate( self::$state['values'] );
		$uploads   = new SQF_Uploads( true );
		$files     = $uploads->validate( $_FILES, self::$state['values'], $result['job'], $result['proofs'] ); // phpcs:ignore WordPress.Security.NonceVerification

		$errors = array_merge( $result['errors'], $files['errors'] );
		if ( $errors ) {
			self::$state['errors'] = self::ordered_errors( $errors );
			SQF_Security::log( 'rejected', array( 'code' => 'validation', 'uuid' => $uuid, 'errors' => array_keys( $errors ) ) );
			return false;
		}

		$record                 = $result['data'];
		$record['submitted_ip'] = $ip;
		$fingerprint            = hash_hmac(
			'sha256',
			mb_strtolower( $record['email'] ) . '|' . $record['job']['id'] . '|' . mb_strtolower( $record['full_name'] ),
			self::token_key()
		);
		$mover = static function ( $from, $to ) use ( $files ) {
			foreach ( $files['files'] as $file ) {
				if ( $file['path'] === $from && isset( $file['source'] ) && 'drawn' === $file['source'] ) {
					return @rename( $from, $to ); // phpcs:ignore -- our own temp file.
				}
			}
			return move_uploaded_file( $from, $to );
		};

		try {
			$outbox = new SQF_Outbox( defined( 'SQF_OUTBOX_DIR' ) ? SQF_OUTBOX_DIR : '', array( ABSPATH, isset( $_SERVER['DOCUMENT_ROOT'] ) ? (string) $_SERVER['DOCUMENT_ROOT'] : '' ) );
			$stored = $outbox->store( $uuid, $fingerprint, $record, $files['files'], $mover, $now_utc );
			if ( 'uuid_conflict' === $stored['status'] ) {
				// A shared (e.g. cached) token was used by someone else: new UUID.
				$uuid   = SQF_Security::uuid4();
				$stored = $outbox->store( $uuid, $fingerprint, $record, $files['files'], $mover, $now_utc );
			}
		} catch ( SQF_Outbox_Exception $e ) {
			self::server_error( $e->getMessage(), $uuid );
			return false;
		} finally {
			$uploads->cleanup();
		}

		if ( 'stored' !== $stored['status'] && 'duplicate' !== $stored['status'] ) {
			self::server_error( 'store_status_' . $stored['status'], $uuid );
			return false;
		}

		$meta = $stored['meta'];
		if ( 'stored' === $stored['status'] ) {
			SQF_Security::log(
				'accepted',
				array(
					'uuid'      => $uuid,
					'reference' => $meta['reference'],
					'job'       => $record['job']['id'],
					'files'     => (string) count( $files['files'] ),
				)
			);
			SQF_Delivery::queue( $meta['submission_uuid'] );
		} else {
			SQF_Security::log( 'duplicate', array( 'uuid' => $uuid, 'reference' => $meta['reference'] ) );
			// The same application again: it does not use up a slot. (The
			// redirect below exits, so the caller's clean-up never runs.)
			SQF_Rate_Limit::release( $ip, self::token_key(), time() );
		}

		$done = bin2hex( random_bytes( 16 ) );
		set_transient(
			'sqf_done_' . $done,
			array(
				'reference'    => $meta['reference'],
				'job_title'    => $meta['job_title'],
				'submitted_at' => $meta['submitted_at'],
			),
			SQF_Config::CONFIRMATION_TTL
		);
		self::redirect_done( $done );
	}

	private static function server_error( $code, $uuid ) {
		self::$state['errors'] = array( 'sqf-form' => 'We could not save your application. Nothing has been submitted. Please try again later.' );
		SQF_Security::log( 'error', array( 'code' => $code, 'uuid' => $uuid ) );
	}

	private static function redirect_done( $token ) {
		$url = add_query_arg( 'sqf_done', $token, get_permalink() );
		wp_safe_redirect( $url, 303 );
		exit;
	}

	/**
	 * Puts errors in the order the fields appear on the form. Proof uploads
	 * are checked after the other fields but sit under their own
	 * qualification or job, so their errors are placed there.
	 */
	private static function ordered_errors( array $errors ) {
		$quals = array_keys( SQF_Config::qualification_rows() );
		$rank  = static function ( $id ) use ( $quals ) {
			if ( 'sqf-form' === $id ) {
				return -1;
			}
			if ( preg_match( '/^sqf-(proof_)?q[-_]([a-z_]+?)(?:-|$)/', $id, $m ) && in_array( $m[2], $quals, true ) ) {
				return 100 + 2 * array_search( $m[2], $quals, true ) + ( '' !== $m[1] ? 1 : 0 );
			}
			if ( preg_match( '/^sqf-(proof_)?qa[-_]([0-9]+)/', $id, $m ) ) {
				return 200 + 2 * (int) $m[2] + ( '' !== $m[1] ? 1 : 0 );
			}
			if ( 'sqf-fresher' === $id ) {
				return 299;
			}
			if ( preg_match( '/^sqf-(proof_)?exp[-_]([0-9]+)/', $id, $m ) ) {
				return 300 + 2 * (int) $m[2] + ( '' !== $m[1] ? 1 : 0 );
			}
			if ( in_array( $id, array( 'sqf-current_ctc', 'sqf-notice_period' ), true ) ) {
				return 400;
			}
			if ( 0 === strpos( $id, 'sqf-doc_' ) || 'sqf-documents' === $id ) {
				return 500;
			}
			if ( 'sqf-declaration_accept' === $id ) {
				return 600;
			}
			if ( 'sqf-signature' === $id ) {
				return 700;
			}
			return 0; // Position, personal details and address come first.
		};
		$keys = array_keys( $errors );
		$pos  = array_flip( $keys );
		usort(
			$keys,
			static function ( $a, $b ) use ( $rank, $pos ) {
				return array( $rank( $a ), $pos[ $a ] ) <=> array( $rank( $b ), $pos[ $b ] );
			}
		);
		$ordered = array();
		foreach ( $keys as $id ) {
			$ordered[ $id ] = $errors[ $id ];
		}
		return $ordered;
	}

	// ------------------------------------------------------------------------
	// Rendering
	// ------------------------------------------------------------------------

	public static function shortcode() {
		// Block themes run wptexturize over the finished page, which would turn
		// the " - " in job titles back into a long dash. Only pages that show
		// this form get the filter.
		add_filter( 'no_texturize_tags', array( __CLASS__, 'no_texturize_tags' ) );
		ob_start();
		if ( isset( $_GET['sqf_done'] ) && ! self::$state['submitted'] ) { // phpcs:ignore WordPress.Security.NonceVerification
			self::render_confirmation( (string) wp_unslash( $_GET['sqf_done'] ) ); // phpcs:ignore WordPress.Security.NonceVerification
		} else {
			self::render_form();
		}
		return (string) ob_get_clean();
	}

	/**
	 * Keeps WordPress from "prettifying" dashes and quotes inside the form and
	 * in bold text (the job title on the confirmation page). The filter
	 * `no_texturize_tags` exists since WordPress 2.8 and is read on every
	 * wptexturize() call (verified in WordPress 6.8.5 wp-includes/formatting.php).
	 */
	public static function no_texturize_tags( $tags ) {
		return array_values( array_unique( array_merge( (array) $tags, array( 'form', 'strong' ) ) ) );
	}

	private static function render_confirmation( $token ) {
		$data = null;
		if ( preg_match( '/^[0-9a-f]{32}$/', $token ) ) {
			// Kept until it expires (CONFIRMATION_TTL) so a refresh still shows
			// the reference. It holds only job, reference and time — no PII.
			$data = get_transient( 'sqf_done_' . $token );
		}
		echo '<div class="sqf-apply sqf-confirmation" role="status">';
		if ( is_array( $data ) && SQF_Security::is_reference( $data['reference'] ) ) {
			$when = ( new DateTimeImmutable( $data['submitted_at'] ) )->setTimezone( new DateTimeZone( SQF_Config::TIMEZONE ) );
			echo '<h2>Application submitted</h2>';
			echo '<p>Thank you. We have received your application for <strong>' . esc_html( $data['job_title'] ) . '</strong>.</p>';
			echo '<p class="sqf-reference">Your reference number is <strong>' . esc_html( $data['reference'] ) . '</strong>. Please keep it for any questions about your application.</p>';
			echo '<p>Submitted on ' . esc_html( $when->format( 'j F Y' ) ) . ' at ' . esc_html( $when->format( 'H:i' ) ) . ' IST.</p>';
			echo '<p>Our HR team will review your application. If you are shortlisted, we will contact you by email.</p>';
			echo '<p>Note down the reference number or take a screenshot now. This page can only be reopened for 30 minutes.</p>';
		} else {
			echo '<h2>This confirmation page has expired</h2>';
			echo '<p>If you submitted an application, it has been received. If you need your reference number, contact our HR team with your name and the position you applied for.</p>';
		}
		echo '</div>';
	}

	private static function render_form() {
		$errors = self::$state['errors'];
		$v      = self::$state['values'];
		$token  = self::$state['token'] ?: SQF_Security::issue_token( self::token_key(), time() );
		$jobs   = SQF_Config::open_jobs();
		$job_id = isset( $v['job'] ) && is_string( $v['job'] ) ? $v['job']
			: ( isset( $_GET['job'] ) ? sanitize_key( wp_unslash( $_GET['job'] ) ) : '' ); // phpcs:ignore WordPress.Security.NonceVerification
		$action = add_query_arg( 'sqf_submit', '1', get_permalink() );

		echo '<div class="sqf-apply" id="sqf-form-top">';

		if ( $errors ) {
			$count = count( $errors );
			echo '<div class="sqf-error-summary" role="alert" tabindex="-1" id="sqf-error-summary">';
			echo '<h2>' . esc_html( 1 === $count ? 'There is 1 problem with your application' : "There are {$count} problems with your application" ) . '</h2><ul>';
			foreach ( $errors as $id => $message ) {
				$target = ( 'sqf-form' === $id ) ? 'sqf-form-top' : $id;
				echo '<li><a href="#' . esc_attr( $target ) . '">' . esc_html( $message ) . '</a></li>';
			}
			echo '</ul>';
			if ( self::$state['submitted'] ) {
				echo '<p>Files are not kept after an error. Please select your documents and add your signature again.</p>';
			}
			echo '</div>';
		} else {
			echo '<div class="sqf-intro">';
			echo '<h2>Before you start</h2>';
			echo '<p>This takes about 15 minutes. You will need:</p><ul>';
			echo '<li>your CV (PDF) and a recent photograph (JPG or PNG);</li>';
			echo '<li>details of your education and work experience;</li>';
			echo '<li>a scan or photo of the mark sheet or certificate for each qualification you enter (PDF, JPG or PNG);</li>';
			echo '<li>a proof for each job you enter: an experience or relieving letter, offer or appointment letter, salary slip or employee ID card (PDF, JPG or PNG).</li></ul>';
			echo '<p>Each file can be up to 5 MB, and all files together up to ' . (int) ( SQF_Config::MAX_TOTAL_BYTES / 1000000 ) . ' MB. Do not upload your Aadhaar card or any document showing your Aadhaar number.</p>';
			echo '</div>';
		}

		echo '<form class="sqf-form" method="post" enctype="multipart/form-data" novalidate action="' . esc_url( $action ) . '">';
		echo '<input type="hidden" name="sqf_token" value="' . esc_attr( $token ) . '">';
		echo '<div class="sqf-hp" aria-hidden="true"><label for="sqf-website">Leave this field empty</label><input type="text" id="sqf-website" name="website" tabindex="-1" autocomplete="off" value=""></div>';
		echo '<p class="sqf-required-note">Fields marked <span class="sqf-star">*</span> are required.</p>';

		// A. Position.
		self::fieldset_open( 'Position' );
		echo '<div class="sqf-field' . ( isset( $errors['sqf-job'] ) ? ' sqf-has-error' : '' ) . '">';
		self::label( 'sqf-job', 'Position applied for', true );
		self::error_text( 'sqf-job', $errors );
		$described = self::described( 'sqf-job', $errors, true );
		// Inside the careers page: which team each post is in, and the teams'
		// names, so the page can ask for one team's posts (2026-12-16).
		$team_of    = array();
		$team_names = array();
		if ( self::embed_origins() ) {
			foreach ( SQF_Config::teams() as $team => $info ) {
				$team_names[ $team ] = $info['label'];
				foreach ( $info['jobs'] as $team_job ) {
					$team_of[ $team_job ] = $team;
				}
			}
			echo '<p class="sqf-team-note" data-sqf-team-note hidden></p>';
		}
		echo '<select id="sqf-job" name="job"' . $described . ' required'
			. ( $team_names ? ' data-teams="' . esc_attr( wp_json_encode( $team_names ) ) . '" data-parents="' . esc_attr( implode( ' ', self::embed_origins() ) ) . '"' : '' ) . '>';
		echo '<option value="">Select a position</option>';
		// Grouped by category so a long list is easy to scan.
		foreach ( SQF_Config::categories() as $category => $group_label ) {
			$in_group = array_filter(
				$jobs,
				static function ( $job ) use ( $category ) {
					return $job['category'] === $category;
				}
			);
			if ( ! $in_group ) {
				continue;
			}
			echo '<optgroup label="' . esc_attr( $group_label ) . '">';
			foreach ( $in_group as $id => $job ) {
				$age_attr = '';
				if ( isset( $job['min_age'] ) || isset( $job['max_age'] ) ) { // Only posts with their own limit.
					list( $min_age, $max_age ) = SQF_Config::age_range( $job );
					$age_attr = ' data-age="' . esc_attr( $min_age . '-' . $max_age ) . '"';
				}
				echo '<option value="' . esc_attr( $id ) . '" data-category="' . esc_attr( $job['category'] ) . '" data-bed-ctet="' . esc_attr( $job['bed_ctet'] ) . '" data-pg="' . ( empty( $job['pg_required'] ) ? '0' : '1' ) . '"' . $age_attr . ( isset( $team_of[ $id ] ) ? ' data-team="' . esc_attr( $team_of[ $id ] ) . '"' : '' ) . sqf_selected_attr( $job_id === $id ) . '>' . esc_html( $job['title'] ) . '</option>';
			}
			echo '</optgroup>';
		}
		echo '</select>';
		$selected  = isset( $jobs[ $job_id ] ) ? $jobs[ $job_id ] : null;
		$age_hint  = '';
		if ( $selected && ( isset( $selected['min_age'] ) || isset( $selected['max_age'] ) ) ) {
			list( $min_age, $max_age ) = SQF_Config::age_range( $selected );
			$age_hint = "Age limit for this post: {$min_age} to {$max_age} years.";
		}
		echo '<p class="sqf-hint" id="sqf-job-hint" aria-live="polite" data-sqf-age-hint>' . esc_html( $age_hint ) . '</p>';
		echo '</div>';
		self::fieldset_close();

		// B. Personal details: two rows of three (2026-12-09).
		self::fieldset_open( 'Personal details' );
		echo '<div class="sqf-cols sqf-cols-3">';
		self::input( 'full_name', 'Full name', $v, $errors, array( 'required' => true, 'autocomplete' => 'name', 'maxlength' => 140 ) );
		self::input( 'dob', 'Date of birth', $v, $errors, array( 'required' => true, 'type' => 'date', 'autocomplete' => 'bday', 'hint' => 'For example 15/08/1995.' ) );
		// Optional since 2026-12-09 (manager's review).
		self::input( 'parent_name', "Father's / Husband's name", $v, $errors, array( 'maxlength' => 140 ) );
		self::input( 'mobile', 'Mobile number', $v, $errors, array( 'required' => true, 'type' => 'tel', 'autocomplete' => 'tel-national', 'hint' => '10-digit Indian mobile number.', 'maxlength' => 20 ) );
		self::input( 'email', 'Email address', $v, $errors, array( 'required' => true, 'type' => 'email', 'autocomplete' => 'email', 'maxlength' => 140 ) );
		self::input( 'email_confirm', 'Confirm email address', $v, $errors, array( 'required' => true, 'type' => 'email', 'autocomplete' => 'off', 'maxlength' => 140 ) );
		echo '</div>';
		self::fieldset_close();

		// C. Address: line 1, line 2 and city in one row, state and PIN below.
		self::fieldset_open( 'Address' );
		echo '<div class="sqf-cols sqf-cols-addr">';
		self::input( 'addr1', 'Address line 1', $v, $errors, array( 'required' => true, 'autocomplete' => 'address-line1', 'maxlength' => 200 ) );
		self::input( 'addr2', 'Address line 2', $v, $errors, array( 'autocomplete' => 'address-line2', 'maxlength' => 200 ) );
		self::input( 'city', 'City / town', $v, $errors, array( 'required' => true, 'autocomplete' => 'address-level2', 'maxlength' => 100 ) );
		self::select( 'state', 'State / union territory', SQF_Config::states(), $v, $errors, true, 'address-level1' );
		self::input( 'pin', 'PIN code', $v, $errors, array( 'required' => true, 'autocomplete' => 'postal-code', 'inputmode' => 'numeric', 'maxlength' => 6, 'pattern' => '[1-9][0-9]{5}' ) );
		echo '</div>';
		self::fieldset_close();

		// D. Qualifications: one table (2026-12-09). Added rows are all
		// rendered; the script hides the empty ones behind "+ Add qualification".
		self::fieldset_open( 'Educational qualifications', 'Fill in one row for each qualification and attach its mark sheet or certificate: one file, PDF, JPG or PNG, up to 5 MB (put all pages in one PDF, or one clear photo).' );
		$q = ( isset( $v['q'] ) && is_array( $v['q'] ) ) ? $v['q'] : array();
		echo '<div class="sqf-table-wrap"><table class="sqf-table sqf-edu"><thead><tr>';
		foreach ( array( 'Qualification', 'Degree / Stream', 'School / College / University', 'Year of passing', 'Percentage / Grade', 'Certificate' ) as $heading ) {
			echo '<th scope="col">' . esc_html( $heading ) . '</th>';
		}
		echo '<th scope="col"><span class="sqf-sr">Remove</span></th></tr></thead><tbody>';
		foreach ( SQF_Config::qualification_rows() as $key => $row ) {
			$req = array(
				'class_x'         => 'always',
				'class_xii'       => 'always',
				'graduation'      => 'academic',
				'post_graduation' => 'pg',
				'bed'             => 'teaching',
				'ctet'            => 'teaching',
			)[ $key ];
			self::qualification_tr( $key, $row, isset( $q[ $key ] ) && is_array( $q[ $key ] ) ? $q[ $key ] : array(), $errors, $req );
		}
		$qa = ( isset( $v['qa'] ) && is_array( $v['qa'] ) ) ? $v['qa'] : array();
		for ( $i = 0; $i < SQF_Config::MAX_ADDITIONAL_QUALIFICATIONS; $i++ ) {
			self::additional_tr( $i, (array) ( $qa[ $i ] ?? array() ), $errors );
		}
		echo '</tbody></table></div>';
		self::add_button( 'qualification', 'You can add up to %d more (for example Post graduation, Ph.D., Diploma).' );
		self::fieldset_close();

		// E. Experience: one table, two rows shown, up to 10 (2026-12-09).
		self::fieldset_open( 'Work experience', 'Start with your latest job. Attach one proof for each job: an experience or relieving letter, offer or appointment letter, salary slip, or employee ID card (PDF, JPG or PNG, up to 5 MB). You may cover your bank account number.' );
		self::checkbox( 'fresher', 'I am a fresher (no work experience)', $v, $errors );
		$exp = ( isset( $v['exp'] ) && is_array( $v['exp'] ) ) ? $v['exp'] : array();
		echo '<div class="sqf-experience"><div class="sqf-table-wrap"><table class="sqf-table sqf-work"><thead><tr><th scope="col"><span class="sqf-sr">Job</span>#</th>';
		foreach ( array( 'Designation', 'Organisation', 'From', 'To', 'Proof' ) as $heading ) {
			echo '<th scope="col">' . esc_html( $heading ) . '</th>';
		}
		echo '<th scope="col"><span class="sqf-sr">Remove</span></th></tr></thead><tbody>';
		for ( $i = 0; $i < SQF_Config::MAX_EXPERIENCE_ROWS; $i++ ) {
			self::experience_tr( $i, (array) ( $exp[ $i ] ?? array() ), $errors, $i >= SQF_Config::VISIBLE_EXPERIENCE_ROWS );
		}
		echo '</tbody></table></div>';
		self::add_button( 'experience', 'You can add up to %d more jobs.' );
		echo '<p class="sqf-total" aria-live="polite" data-sqf-total></p>';
		echo '</div>';
		self::fieldset_close();

		// F. Current employment. Expected CTC removed on 2026-12-09.
		self::fieldset_open( 'Salary and notice period', 'Only if you are currently working. Give salary in LPA (lakh rupees per year) as a number only, for example 6 or 6.5.' );
		$employed = self::currently_employed( $v );
		echo '<div class="sqf-cols sqf-cols-2">';
		self::input( 'current_ctc', 'Current CTC (LPA)', $v, $errors, array( 'required' => array( 'employed', $employed ), 'inputmode' => 'decimal', 'maxlength' => 7 ) );
		self::select( 'notice_period', 'Notice period', SQF_Config::notice_periods(), $v, $errors, array( 'employed', $employed ), 'off' );
		echo '</div>';
		self::fieldset_close();

		// G. Documents: CV and photograph side by side.
		self::fieldset_open( 'Documents', 'Each file up to 5 MB; all files together up to ' . (int) ( SQF_Config::MAX_TOTAL_BYTES / 1000000 ) . ' MB. Mark sheets, certificates and job proofs are uploaded in the tables above. Do not upload your Aadhaar card.' );
		echo '<div id="sqf-documents" tabindex="-1">';
		self::error_text( 'sqf-documents', $errors );
		echo '</div><div class="sqf-cols sqf-cols-2">';
		foreach ( SQF_Config::document_slots() as $slot => $config ) {
			$inputs = SQF_Config::slot_inputs( $slot );
			$req    = array(
				'always'            => 'always',
				'academic'          => 'academic',
				'bed_ctet_required' => 'teaching',
				'never'             => 'optional',
			)[ $config['required'] ];
			$teaching = ! empty( $config['teaching'] );
			echo '<div class="sqf-doc-slot' . ( $teaching ? ' sqf-teaching' : '' ) . '">';
			foreach ( $inputs as $n => $input ) {
				$label = $config['label'] . ( count( $inputs ) > 1 ? ' (file ' . ( $n + 1 ) . ')' : '' );
				self::file_input( $input, $label, $config['types'], $errors, 0 === $n ? $req : 'optional', $teaching && 0 === $n );
			}
			echo '</div>';
		}
		echo '</div>';
		self::fieldset_close();

		// H. Declaration and signature. "Type your full name" was removed on
		// 2026-12-09; the validator records the full name as the typed name.
		self::fieldset_open( 'Declaration' );
		echo '<div class="sqf-declaration" id="sqf-declaration-text"><p>' . esc_html( SQF_Config::DECLARATION_TEXT ) . '</p><p class="sqf-version">Declaration version ' . esc_html( SQF_Config::DECLARATION_VERSION ) . '</p></div>';
		self::checkbox( 'declaration_accept', 'I accept the declaration above', $v, $errors, null, null, null, 'always' );
		self::signature( $errors );
		self::checkbox( 'talent_pool', SQF_Config::TALENT_POOL_TEXT, $v, $errors );
		echo '<div class="sqf-privacy"><h3>How we use your information</h3><p>Sequoia Fitness and Sports Technology uses the information and documents you submit only to assess your application. They are kept for 12 months after a decision, or for 24 months if you tick the box above. To ask for your data to be deleted, contact our HR team. <strong>(DRAFT: to be approved by HR.)</strong></p></div>';
		self::fieldset_close();

		echo '<div class="sqf-actions"><button type="submit" class="sqf-submit">Submit application</button></div>';
		echo '<div class="sqf-live" aria-live="polite" data-sqf-live></div>';
		echo '</form></div>';
	}

	// ------------------------------------------------------------------------
	// Field helpers (all output escaped)
	// ------------------------------------------------------------------------

	private static function fieldset_open( $legend, $hint = '' ) {
		// A heading inside the legend lets screen-reader users jump between sections.
		echo '<fieldset class="sqf-section"><legend><h2 class="sqf-section-title">' . esc_html( $legend ) . '</h2></legend>';
		if ( $hint ) {
			echo '<p class="sqf-hint">' . esc_html( $hint ) . '</p>';
		}
	}

	private static function fieldset_close() {
		echo '</fieldset>';
	}

	/** True when the submitted values say the applicant works somewhere now. */
	private static function currently_employed( array $values ) {
		if ( '1' === self::value( $values, 'fresher' ) || ! isset( $values['exp'] ) || ! is_array( $values['exp'] ) ) {
			return false;
		}
		foreach ( $values['exp'] as $row ) {
			if ( is_array( $row ) && '1' === self::value( $row, 'current' ) ) {
				return true;
			}
		}
		return false;
	}

	/**
	 * Required marker: a red asterisk (screen readers hear "required");
	 * optional fields have no mark. $when: always | optional | academic | pg |
	 * teaching, or array( 'employed', bool ) for fields required only while
	 * the applicant is currently working. Post-dependent markers say which
	 * posts need the field until a post is chosen; the script then shows a
	 * plain asterisk or nothing (assets/sqf-form.js, setMarker()).
	 */
	private static function req_marker( $when ) {
		if ( is_array( $when ) ) {
			echo ' <span class="sqf-req" data-req="employed">' . self::req_inner( $when[1] ) . '</span>';
			return;
		}
		$note = array(
			'academic' => 'for academic posts',
			'pg'       => 'for some posts',
			'teaching' => 'for PGT/TGT posts',
		);
		$inner = isset( $note[ $when ] ) ? self::req_inner( true, $note[ $when ] ) : self::req_inner( 'always' === $when );
		echo ' <span class="sqf-req" data-req="' . esc_attr( $when ) . '">' . $inner . '</span>'; // phpcs:ignore -- built from fixed strings.
	}

	private static function req_inner( $required, $note = '' ) {
		if ( ! $required ) {
			return '';
		}
		return '<span class="sqf-star" aria-hidden="true">*</span><span class="sqf-sr">required</span>'
			. ( '' !== $note ? ' <span class="sqf-req-note">' . esc_html( $note ) . '</span>' : '' );
	}

	private static function label( $id, $text, $required ) {
		echo '<label for="' . esc_attr( $id ) . '">' . esc_html( $text );
		self::req_marker( true === $required ? 'always' : ( false === $required ? 'optional' : $required ) );
		echo '</label>';
	}

	private static function error_text( $id, array $errors ) {
		if ( isset( $errors[ $id ] ) ) {
			echo '<p class="sqf-error" id="' . esc_attr( $id ) . '-error"><span class="sqf-error-icon" aria-hidden="true">!</span> <span class="sqf-sr">Error: </span>' . esc_html( $errors[ $id ] ) . '</p>';
		}
	}

	/** aria-describedby / aria-invalid attributes. */
	private static function described( $id, array $errors, $has_hint = false ) {
		$ids = array();
		if ( $has_hint ) {
			$ids[] = $id . '-hint';
		}
		if ( isset( $errors[ $id ] ) ) {
			$ids[] = $id . '-error';
		}
		$out = $ids ? ' aria-describedby="' . esc_attr( implode( ' ', $ids ) ) . '"' : '';
		return $out . ( isset( $errors[ $id ] ) ? ' aria-invalid="true"' : '' );
	}

	private static function value( array $source, $key ) {
		return ( isset( $source[ $key ] ) && is_string( $source[ $key ] ) ) ? $source[ $key ] : '';
	}

	private static function input( $name, $label, array $values, array $errors, array $opts = array(), $id = null, $value = null ) {
		$id       = $id ?: 'sqf-' . $name;
		$required = isset( $opts['required'] ) ? $opts['required'] : false;
		$hint     = isset( $opts['hint'] ) ? $opts['hint'] : '';
		$value    = null === $value ? self::value( $values, $name ) : $value;
		echo '<div class="sqf-field' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		self::label( $id, $label, $required );
		if ( $hint ) {
			echo '<p class="sqf-hint" id="' . esc_attr( $id ) . '-hint">' . esc_html( $hint ) . '</p>';
		}
		self::error_text( $id, $errors );
		$attrs = '';
		foreach ( array( 'autocomplete', 'inputmode', 'maxlength', 'pattern' ) as $attr ) {
			if ( isset( $opts[ $attr ] ) ) {
				$attrs .= ' ' . $attr . '="' . esc_attr( (string) $opts[ $attr ] ) . '"';
			}
		}
		if ( true === $required ) {
			$attrs .= ' required';
		}
		if ( ! empty( $opts['readonly'] ) ) {
			$attrs .= ' readonly';
		}
		$class = isset( $opts['class'] ) ? ' class="' . esc_attr( $opts['class'] ) . '"' : '';
		$type  = isset( $opts['type'] ) ? $opts['type'] : 'text';
		echo '<input type="' . esc_attr( $type ) . '" id="' . esc_attr( $id ) . '" name="' . esc_attr( $name ) . '" value="' . esc_attr( $value ) . '"' . $class . $attrs . self::described( $id, $errors, (bool) $hint ) . '>';
		echo '</div>';
	}

	private static function select( $name, $label, array $options, array $values, array $errors, $required, $autocomplete, $hint = '' ) {
		$id      = 'sqf-' . $name;
		$current = self::value( $values, $name );
		echo '<div class="sqf-field' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		self::label( $id, $label, $required );
		if ( $hint ) {
			echo '<p class="sqf-hint" id="' . esc_attr( $id ) . '-hint">' . esc_html( $hint ) . '</p>';
		}
		self::error_text( $id, $errors );
		echo '<select id="' . esc_attr( $id ) . '" name="' . esc_attr( $name ) . '" autocomplete="' . esc_attr( $autocomplete ) . '"' . ( true === $required ? ' required' : '' ) . self::described( $id, $errors, (bool) $hint ) . '>';
		echo '<option value="">Select</option>';
		foreach ( $options as $option ) {
			echo '<option value="' . esc_attr( $option ) . '"' . sqf_selected_attr( $current === $option ) . '>' . esc_html( $option ) . '</option>';
		}
		echo '</select></div>';
	}

	private static function checkbox( $name, $label, array $values, array $errors, $id = null, $input_name = null, $checked = null, $req = null ) {
		$id      = $id ?: 'sqf-' . $name;
		$checked = null === $checked ? ( '1' === self::value( $values, $name ) ) : $checked;
		echo '<div class="sqf-field sqf-check' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		self::error_text( $id, $errors );
		echo '<input type="checkbox" id="' . esc_attr( $id ) . '" name="' . esc_attr( $input_name ?: $name ) . '" value="1"' . ( $checked ? ' checked' : '' ) . self::described( $id, $errors ) . '>';
		echo '<label for="' . esc_attr( $id ) . '">' . esc_html( $label );
		if ( null !== $req ) {
			self::req_marker( $req );
		}
		echo '</label>';
		echo '</div>';
	}

	/** "School / board", "College / university"... for the third column. */
	private static function board_label( $key ) {
		if ( 'class_x' === $key || 'class_xii' === $key ) {
			return 'School / board';
		}
		return 'ctet' === $key ? 'Board' : 'College / university';
	}

	/** One fixed row of the education table. */
	private static function qualification_tr( $key, array $row, array $values, array $errors, $req ) {
		$name    = 'q[' . $key . ']';
		$id      = 'sqf-q-' . $key;
		$classes = 'sqf-qrow' . ( $row['teaching'] ? ' sqf-teaching' : '' ) . ( 'post_graduation' === $key ? ' sqf-pg-only' : '' );
		$for     = ' for ' . $row['label'];
		$grade   = array(
			'class_x'         => 'e.g. 78.4%',
			'class_xii'       => 'e.g. 82%',
			'graduation'      => 'e.g. 8.2/10',
			'post_graduation' => 'e.g. 71%',
			'bed'             => 'e.g. 75%',
			'ctet'            => 'e.g. 70% or Qualified',
		)[ $key ];
		echo '<tr class="' . esc_attr( $classes ) . '" data-req="' . esc_attr( $req ) . '">';
		echo '<th scope="row" class="sqf-qual-cell">' . esc_html( $row['short'] );
		self::req_marker( $req );
		if ( ! empty( $row['note'] ) ) {
			echo '<small>' . esc_html( $row['note'] ) . '</small>';
		}
		if ( $row['teaching'] ) {
			echo ' <span class="sqf-teaching-note">Only for teaching posts</span>';
		}
		echo '</th>';
		if ( null === $row['degree'] ) {
			echo '<td class="sqf-cell sqf-na"><span aria-hidden="true">-</span></td>';
		} else {
			$optional = 'subjects' === $row['degree'];
			self::cell_input( $name, $row['degree'], $id, $row['degree_label'] . ( $optional ? ' (optional)' : '' ), $for, $values, $errors, array( 'maxlength' => 140, 'placeholder' => $row['degree_hint'] ) );
		}
		self::cell_input( $name, 'board', $id, self::board_label( $key ), $for, $values, $errors, array( 'maxlength' => 140 ) );
		self::cell_year( $name, $id, $for, $values, $errors );
		self::cell_input( $name, 'grade', $id, 'Percentage / grade', $for, $values, $errors, array( 'maxlength' => 32, 'placeholder' => $grade ) );
		self::cell_file( 'proof_q_' . $key, 'Certificate', $for, $errors );
		echo '<td class="sqf-x"></td></tr>';
	}

	/** An added row of the education table; its Qualification is a list. */
	private static function additional_tr( $i, array $values, array $errors ) {
		$name = 'qa[' . $i . ']';
		$id   = 'sqf-qa-' . $i;
		$for  = ' for added qualification ' . ( $i + 1 );
		$kid  = $id . '-kind';
		$kind = self::value( $values, 'kind' );
		echo '<tr class="sqf-qrow" data-sqf-extra>';
		echo '<td class="sqf-cell' . ( isset( $errors[ $kid ] ) ? ' sqf-has-error' : '' ) . '">';
		echo '<label class="sqf-cell-label" for="' . esc_attr( $kid ) . '">Qualification<span class="sqf-sr">' . esc_html( $for ) . '</span></label>';
		self::error_text( $kid, $errors );
		echo '<select id="' . esc_attr( $kid ) . '" name="' . esc_attr( $name . '[kind]' ) . '"' . self::described( $kid, $errors ) . '><option value="">Choose</option>';
		foreach ( SQF_Config::additional_kinds() as $option ) {
			echo '<option value="' . esc_attr( $option ) . '"' . sqf_selected_attr( $kind === $option ) . '>' . esc_html( $option ) . '</option>';
		}
		echo '</select></td>';
		self::cell_input( $name, 'name', $id, 'Degree / course', $for, $values, $errors, array( 'maxlength' => 140, 'placeholder' => 'e.g. M.Sc. Maths' ) );
		self::cell_input( $name, 'board', $id, 'School / college / university', $for, $values, $errors, array( 'maxlength' => 140 ) );
		self::cell_year( $name, $id, $for, $values, $errors );
		self::cell_input( $name, 'grade', $id, 'Percentage / grade', $for, $values, $errors, array( 'maxlength' => 32 ) );
		self::cell_file( 'proof_qa_' . $i, 'Certificate', $for, $errors );
		echo '<td class="sqf-x"><button type="button" class="sqf-row-remove" hidden data-sqf-remove aria-label="' . esc_attr( 'Remove added qualification ' . ( $i + 1 ) ) . '">&times;</button></td></tr>';
	}

	/** One row of the work experience table. */
	private static function experience_tr( $i, array $values, array $errors, $extra ) {
		$id   = 'sqf-exp-' . $i;
		$name = 'exp[' . $i . ']';
		$for  = ' for job ' . ( $i + 1 );
		$hint = 0 === $i ? array( 'e.g. TGT Maths', 'e.g. DAV Public School' ) : ( 1 === $i ? array( 'e.g. Maths Tutor', 'e.g. ABC Coaching' ) : array( '', '' ) );
		echo '<tr class="sqf-exp-row" data-sqf-exp' . ( $extra ? ' data-sqf-extra' : '' ) . '>';
		echo '<th scope="row" class="sqf-num"><span class="sqf-num-word">Job </span><span data-sqf-num>' . ( $i + 1 ) . '</span></th>';
		self::cell_input( $name, 'designation', $id, 'Designation', $for, $values, $errors, array( 'maxlength' => 140, 'placeholder' => $hint[0] ) );
		self::cell_input( $name, 'organisation', $id, 'Organisation', $for, $values, $errors, array( 'maxlength' => 140, 'placeholder' => $hint[1] ) );
		self::cell_input( $name, 'from', $id, 'From', $for, $values, $errors, array( 'type' => 'month', 'maxlength' => 7, 'placeholder' => 'YYYY-MM' ) );
		$tid = $id . '-to';
		$cid = $id . '-current';
		$bad = isset( $errors[ $tid ] ) || isset( $errors[ $cid ] );
		echo '<td class="sqf-cell' . ( $bad ? ' sqf-has-error' : '' ) . '">';
		echo '<label class="sqf-cell-label" for="' . esc_attr( $tid ) . '">To<span class="sqf-sr">' . esc_html( $for ) . '</span></label>';
		self::error_text( $tid, $errors );
		self::error_text( $cid, $errors );
		echo '<input type="month" id="' . esc_attr( $tid ) . '" name="' . esc_attr( $name . '[to]' ) . '" value="' . esc_attr( self::value( $values, 'to' ) ) . '" maxlength="7" placeholder="YYYY-MM"' . self::described( $tid, $errors ) . '>';
		echo '<span class="sqf-current"><input type="checkbox" id="' . esc_attr( $cid ) . '" name="' . esc_attr( $name . '[current]' ) . '" value="1"' . ( '1' === self::value( $values, 'current' ) ? ' checked' : '' ) . self::described( $cid, $errors ) . '>';
		echo '<label for="' . esc_attr( $cid ) . '">Currently working here<span class="sqf-sr">' . esc_html( $for ) . '</span></label></span>';
		echo '</td>';
		self::cell_file( 'proof_exp_' . $i, 'Proof', $for, $errors );
		echo '<td class="sqf-x">' . ( $extra ? '<button type="button" class="sqf-row-remove" hidden data-sqf-remove aria-label="' . esc_attr( 'Remove job ' . ( $i + 1 ) ) . '">&times;</button>' : '' ) . '</td></tr>';
	}

	/**
	 * A text cell. The label is shown above the box on phones and read out by
	 * screen readers (with which row it belongs to); on wider screens the
	 * column heading shows it instead.
	 */
	private static function cell_input( $name, $key, $row_id, $label, $for, array $values, array $errors, array $opts ) {
		$id = $row_id . '-' . $key;
		echo '<td class="sqf-cell' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		echo '<label class="sqf-cell-label" for="' . esc_attr( $id ) . '">' . esc_html( $label ) . '<span class="sqf-sr">' . esc_html( $for ) . '</span></label>';
		self::error_text( $id, $errors );
		$attrs = '';
		foreach ( array( 'inputmode', 'maxlength', 'placeholder' ) as $attr ) {
			if ( isset( $opts[ $attr ] ) && '' !== $opts[ $attr ] ) {
				$attrs .= ' ' . $attr . '="' . esc_attr( (string) $opts[ $attr ] ) . '"';
			}
		}
		$type = isset( $opts['type'] ) ? $opts['type'] : 'text';
		echo '<input type="' . esc_attr( $type ) . '" id="' . esc_attr( $id ) . '" name="' . esc_attr( $name . '[' . $key . ']' ) . '" value="' . esc_attr( self::value( $values, $key ) ) . '"' . $attrs . self::described( $id, $errors ) . '>';
		echo '</td>';
	}

	/** Year of passing: a list from this year back to 1950. */
	private static function cell_year( $name, $row_id, $for, array $values, array $errors ) {
		$id      = $row_id . '-year';
		$current = self::value( $values, 'year' );
		$latest  = (int) ( new DateTimeImmutable( 'now', new DateTimeZone( SQF_Config::TIMEZONE ) ) )->format( 'Y' );
		$years   = range( $latest, 1950 );
		echo '<td class="sqf-cell' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		echo '<label class="sqf-cell-label" for="' . esc_attr( $id ) . '">Year of passing<span class="sqf-sr">' . esc_html( $for ) . '</span></label>';
		self::error_text( $id, $errors );
		echo '<select id="' . esc_attr( $id ) . '" name="' . esc_attr( $name . '[year]' ) . '"' . self::described( $id, $errors ) . '><option value="">Select</option>';
		if ( '' !== $current && ! in_array( (int) $current, $years, true ) ) {
			echo '<option value="' . esc_attr( $current ) . '" selected>' . esc_html( $current ) . '</option>'; // Keeps what was sent, so its error makes sense.
		}
		foreach ( $years as $year ) {
			echo '<option value="' . $year . '"' . sqf_selected_attr( (string) $year === $current ) . '>' . $year . '</option>';
		}
		echo '</select></td>';
	}

	/**
	 * The proof upload in a table row. Required for every row that is filled
	 * in; the script shows the chosen file name on the "Attach" button.
	 */
	private static function cell_file( $name, $label, $for, array $errors ) {
		$id     = 'sqf-' . $name;
		$accept = array( '.pdf', 'application/pdf', '.jpg', '.jpeg', 'image/jpeg', '.png', 'image/png' );
		echo '<td class="sqf-cell sqf-cell-file' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		echo '<label class="sqf-cell-label" for="' . esc_attr( $id ) . '">' . esc_html( $label ) . '<span class="sqf-sr">' . esc_html( $for ) . '</span></label>';
		self::error_text( $id, $errors );
		echo '<span class="sqf-attach"><input type="file" id="' . esc_attr( $id ) . '" name="' . esc_attr( $name ) . '" accept="' . esc_attr( implode( ',', $accept ) ) . '" data-max-bytes="' . esc_attr( (string) SQF_Config::MAX_FILE_BYTES ) . '"' . self::described( $id, $errors ) . '><span class="sqf-attach-text" aria-hidden="true" data-sqf-attach-text>Attach</span></span>';
		echo '<p class="sqf-file-msg" data-sqf-file-msg aria-live="polite"></p>';
		echo '</td>';
	}

	/** "+ Add ..." under a table; shown by the script (without it all rows show). */
	private static function add_button( $what, $count_text ) {
		echo '<div class="sqf-add-row" hidden data-sqf-add-wrap><button type="button" class="sqf-secondary" data-sqf-add>+ Add ' . esc_html( $what ) . '</button> <span class="sqf-hint" data-sqf-add-count data-text="' . esc_attr( $count_text ) . '"></span></div>';
	}

	private static function file_input( $name, $label, array $types, array $errors, $req, $teaching_note ) {
		$id     = 'sqf-' . $name;
		$accept = array();
		foreach ( $types as $type ) {
			$accept = array_merge( $accept, 'pdf' === $type ? array( '.pdf', 'application/pdf' ) : ( 'png' === $type ? array( '.png', 'image/png' ) : array( '.jpg', '.jpeg', 'image/jpeg' ) ) );
		}
		$hint = implode( ', ', array_map( 'strtoupper', $types ) ) . ', up to 5 MB.';
		echo '<div class="sqf-field' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		self::label( $id, $label, 'always' === $req ? true : ( 'optional' === $req ? false : $req ) );
		if ( $teaching_note ) {
			echo ' <span class="sqf-teaching-note">Only for teaching posts</span>';
		}
		echo '<p class="sqf-hint" id="' . esc_attr( $id ) . '-hint">' . esc_html( $hint ) . '</p>';
		self::error_text( $id, $errors );
		echo '<input type="file" id="' . esc_attr( $id ) . '" name="' . esc_attr( $name ) . '" accept="' . esc_attr( implode( ',', $accept ) ) . '" data-max-bytes="' . esc_attr( (string) SQF_Config::MAX_FILE_BYTES ) . '"' . self::described( $id, $errors, true ) . '>';
		echo '<p class="sqf-file-msg" data-sqf-file-msg aria-live="polite"></p>';
		echo '</div>';
	}

	private static function signature( array $errors ) {
		$id = 'sqf-signature';
		echo '<fieldset class="sqf-row sqf-signature' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '" id="' . esc_attr( $id ) . '" tabindex="-1"><legend>Signature';
		self::req_marker( 'always' );
		echo '</legend>';
		self::error_text( $id, $errors );
		echo '<div class="sqf-sig-draw" hidden data-sqf-sig-draw>';
		echo '<p class="sqf-hint" id="sqf-sig-draw-hint">Sign in the box with your finger or mouse. If you cannot draw, choose "Upload an image instead".</p>';
		echo '<canvas class="sqf-sig-canvas" width="600" height="200" role="img" aria-label="Signature drawing area" aria-describedby="sqf-sig-draw-hint" data-sqf-sig-canvas></canvas>';
		echo '<input type="hidden" name="sig_data" value="" data-sqf-sig-data>';
		echo '<div class="sqf-sig-buttons"><button type="button" class="sqf-secondary" data-sqf-sig-clear>Clear signature</button> <button type="button" class="sqf-link" data-sqf-sig-to-upload>Upload an image instead</button></div>';
		echo '</div>';
		echo '<div class="sqf-sig-upload" data-sqf-sig-upload>';
		echo '<label for="sqf-sig_file">Upload a photo or scan of your signature on white paper</label>';
		echo '<p class="sqf-hint" id="sqf-sig_file-hint">JPG or PNG, up to 5 MB.</p>';
		echo '<input type="file" id="sqf-sig_file" name="sig_file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" data-max-bytes="' . esc_attr( (string) SQF_Config::MAX_FILE_BYTES ) . '" aria-describedby="sqf-sig_file-hint' . ( isset( $errors[ $id ] ) ? ' ' . esc_attr( $id ) . '-error' : '' ) . '">';
		echo '<p class="sqf-file-msg" data-sqf-file-msg aria-live="polite"></p>';
		echo '<button type="button" class="sqf-link" hidden data-sqf-sig-to-draw>Draw my signature instead</button>';
		echo '</div></fieldset>';
	}
}

/** ' selected' attribute helper (WordPress's selected() echoes by default). */
function sqf_selected_attr( $is_selected ) {
	return $is_selected ? ' selected' : '';
}
