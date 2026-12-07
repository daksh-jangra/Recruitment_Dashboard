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
		header( 'X-Frame-Options: SAMEORIGIN' );
		header( "Content-Security-Policy: frame-ancestors 'self'" );
		header( 'X-Content-Type-Options: nosniff' );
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
			if ( in_array( $id, array( 'sqf-current_ctc', 'sqf-expected_ctc', 'sqf-notice_period' ), true ) ) {
				return 400;
			}
			if ( 0 === strpos( $id, 'sqf-doc_' ) || 'sqf-documents' === $id ) {
				return 500;
			}
			if ( in_array( $id, array( 'sqf-declaration_accept', 'sqf-typed_name' ), true ) ) {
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
			echo '<p>Our HR team will review your application. If you are shortlisted, we will contact you using the email address or mobile number you provided.</p>';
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
		echo '<select id="sqf-job" name="job"' . $described . ' required>';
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
				echo '<option value="' . esc_attr( $id ) . '" data-category="' . esc_attr( $job['category'] ) . '" data-bed-ctet="' . esc_attr( $job['bed_ctet'] ) . '" data-pg="' . ( empty( $job['pg_required'] ) ? '0' : '1' ) . '"' . $age_attr . sqf_selected_attr( $job_id === $id ) . '>' . esc_html( $job['title'] ) . '</option>';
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

		// B. Personal details.
		self::fieldset_open( 'Personal details' );
		self::input( 'full_name', 'Full name', $v, $errors, array( 'required' => true, 'autocomplete' => 'name', 'maxlength' => 140 ) );
		self::input( 'dob', 'Date of birth', $v, $errors, array( 'required' => true, 'type' => 'date', 'autocomplete' => 'bday', 'hint' => 'For example 15/08/1995.' ) );
		self::input( 'parent_name', "Father's / Husband's name", $v, $errors, array( 'required' => true, 'maxlength' => 140 ) );
		self::input( 'mobile', 'Mobile number', $v, $errors, array( 'required' => true, 'type' => 'tel', 'autocomplete' => 'tel-national', 'hint' => '10-digit Indian mobile number.', 'maxlength' => 20 ) );
		self::input( 'email', 'Email address', $v, $errors, array( 'required' => true, 'type' => 'email', 'autocomplete' => 'email', 'maxlength' => 140 ) );
		self::input( 'email_confirm', 'Confirm email address', $v, $errors, array( 'required' => true, 'type' => 'email', 'autocomplete' => 'off', 'maxlength' => 140 ) );
		self::fieldset_close();

		// C. Address.
		self::fieldset_open( 'Address' );
		self::input( 'addr1', 'Address line 1', $v, $errors, array( 'required' => true, 'autocomplete' => 'address-line1', 'maxlength' => 200 ) );
		self::input( 'addr2', 'Address line 2', $v, $errors, array( 'autocomplete' => 'address-line2', 'maxlength' => 200 ) );
		self::input( 'city', 'City / town', $v, $errors, array( 'required' => true, 'autocomplete' => 'address-level2', 'maxlength' => 100 ) );
		self::select( 'state', 'State / union territory', SQF_Config::states(), $v, $errors, true, 'address-level1' );
		self::input( 'pin', 'PIN code', $v, $errors, array( 'required' => true, 'autocomplete' => 'postal-code', 'inputmode' => 'numeric', 'maxlength' => 6, 'pattern' => '[1-9][0-9]{5}', 'class' => 'sqf-short' ) );
		self::fieldset_close();

		// D. Qualifications.
		self::fieldset_open( 'Educational qualifications', 'For each qualification you enter, fill in every box: the board, institute or university, the passing year, your percentage or grade (for example 78.4%, 8.2/10 or A1), and the main subjects. Only "Subjects" for Class X may be left empty.' );
		$q = ( isset( $v['q'] ) && is_array( $v['q'] ) ) ? $v['q'] : array();
		foreach ( SQF_Config::qualification_rows() as $key => $row ) {
			$req = array(
				'class_x'         => 'always',
				'class_xii'       => 'always',
				'graduation'      => 'academic',
				'post_graduation' => 'pg',
				'bed'             => 'teaching',
				'ctet'            => 'teaching',
			)[ $key ];
			self::qualification_row( 'q[' . $key . ']', 'sqf-q-' . $key, $row['label'], $row['fixed_name'], isset( $q[ $key ] ) && is_array( $q[ $key ] ) ? $q[ $key ] : array(), $errors, $req, $row['teaching'], 'class_x' !== $key, 'proof_q_' . $key );
		}
		$qa      = ( isset( $v['qa'] ) && is_array( $v['qa'] ) ) ? $v['qa'] : array();
		$more_qa = false;
		// Additional qualifications are all behind "Add more" (2026-12-03); the
		// box opens again when the page comes back with one filled in.
		for ( $i = 0; $i < SQF_Config::MAX_ADDITIONAL_QUALIFICATIONS; $i++ ) {
			if ( ! empty( array_filter( (array) ( $qa[ $i ] ?? array() ), 'is_string' ) ) ) {
				$more_qa = $more_qa || '' !== implode( '', array_map( 'trim', array_filter( (array) $qa[ $i ], 'is_string' ) ) );
			}
		}
		echo '<details class="sqf-more"' . ( $more_qa ? ' open' : '' ) . '><summary>Add more qualifications (up to 5)</summary>';
		for ( $i = 0; $i < SQF_Config::MAX_ADDITIONAL_QUALIFICATIONS; $i++ ) {
			self::qualification_row( 'qa[' . $i . ']', 'sqf-qa-' . $i, 'Additional qualification ' . ( $i + 1 ), null, (array) ( $qa[ $i ] ?? array() ), $errors, 'optional', false, true, 'proof_qa_' . $i );
		}
		echo '</details>';
		self::fieldset_close();

		// E. Experience.
		self::fieldset_open( 'Work experience', 'Enter months as YYYY-MM, for example 2021-06. Total experience is calculated for you.' );
		self::checkbox( 'fresher', 'I am a fresher (no work experience)', $v, $errors );
		$exp      = ( isset( $v['exp'] ) && is_array( $v['exp'] ) ) ? $v['exp'] : array();
		$more_exp = false;
		$shown    = SQF_Config::VISIBLE_EXPERIENCE_ROWS;
		for ( $i = $shown; $i < SQF_Config::MAX_EXPERIENCE_ROWS; $i++ ) {
			if ( isset( $exp[ $i ] ) && is_array( $exp[ $i ] ) && '' !== implode( '', array_map( 'trim', array_filter( $exp[ $i ], 'is_string' ) ) ) ) {
				$more_exp = true;
			}
		}
		echo '<div class="sqf-experience">';
		for ( $i = 0; $i < $shown; $i++ ) {
			self::experience_row( $i, (array) ( $exp[ $i ] ?? array() ), $errors );
		}
		echo '<details class="sqf-more"' . ( $more_exp ? ' open' : '' ) . '><summary>Add more jobs (up to 10)</summary>';
		for ( $i = $shown; $i < SQF_Config::MAX_EXPERIENCE_ROWS; $i++ ) {
			self::experience_row( $i, (array) ( $exp[ $i ] ?? array() ), $errors );
		}
		echo '</details>';
		echo '<p class="sqf-total" aria-live="polite" data-sqf-total></p>';
		echo '</div>';
		self::fieldset_close();

		// F. Current employment.
		self::fieldset_open( 'Salary and notice period', 'Give salary in LPA (lakh rupees per year) as a number only, for example 6 or 6.5.' );
		$employed = self::currently_employed( $v );
		self::input( 'current_ctc', 'Current CTC (LPA)', $v, $errors, array( 'required' => array( 'employed', $employed ), 'inputmode' => 'decimal', 'maxlength' => 7, 'hint' => 'Required if you are currently working.', 'class' => 'sqf-short' ) );
		self::input( 'expected_ctc', 'Expected CTC (LPA)', $v, $errors, array( 'required' => true, 'inputmode' => 'decimal', 'maxlength' => 7, 'class' => 'sqf-short' ) );
		self::select( 'notice_period', 'Notice period', SQF_Config::notice_periods(), $v, $errors, array( 'employed', $employed ), 'off', 'Required if you are currently working.' );
		self::fieldset_close();

		// G. Documents.
		self::fieldset_open( 'Documents', 'PDF, JPG or PNG only. Each file up to 5 MB; all files together up to ' . (int) ( SQF_Config::MAX_TOTAL_BYTES / 1000000 ) . ' MB. Mark sheets, certificates and job proofs are uploaded under each qualification and job above. Do not upload your Aadhaar card.' );
		echo '<div id="sqf-documents" tabindex="-1">';
		self::error_text( 'sqf-documents', $errors );
		echo '</div>';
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
		self::fieldset_close();

		// H. Declaration and signature.
		self::fieldset_open( 'Declaration' );
		echo '<div class="sqf-declaration" id="sqf-declaration-text"><p>' . esc_html( SQF_Config::DECLARATION_TEXT ) . '</p><p class="sqf-version">Declaration version ' . esc_html( SQF_Config::DECLARATION_VERSION ) . '</p></div>';
		self::checkbox( 'declaration_accept', 'I accept the declaration above', $v, $errors, null, null, null, 'always' );
		self::input( 'typed_name', 'Type your full name', $v, $errors, array( 'required' => true, 'maxlength' => 140, 'autocomplete' => 'off', 'hint' => 'Exactly as you entered it in Personal details.' ) );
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

	private static function qualification_row( $name, $id, $label, $fixed_name, array $values, array $errors, $req, $teaching, $subjects_required, $proof_input ) {
		$classes = 'sqf-row sqf-qual' . ( $teaching ? ' sqf-teaching' : '' );
		echo '<fieldset class="' . esc_attr( $classes ) . '" data-req="' . esc_attr( $req ) . '"><legend>' . esc_html( $label );
		self::req_marker( $req );
		if ( $teaching ) {
			echo ' <span class="sqf-teaching-note">Only for teaching posts</span>';
		}
		echo '</legend><div class="sqf-grid">';
		$v = $values;
		if ( null === $fixed_name ) {
			self::sub_input( $name, 'name', $id, 'Qualification / degree', $v, $errors, array( 'maxlength' => 140 ) );
		}
		self::sub_input( $name, 'board', $id, 'Board / institute / university', $v, $errors, array( 'maxlength' => 140 ) );
		self::sub_input( $name, 'year', $id, 'Passing year', $v, $errors, array( 'inputmode' => 'numeric', 'maxlength' => 4, 'class' => 'sqf-short' ) );
		self::sub_input( $name, 'grade', $id, 'Percentage / grade', $v, $errors, array( 'maxlength' => 32, 'class' => 'sqf-short' ) );
		$sid = $id . '-subjects';
		echo '<div class="sqf-field sqf-wide' . ( isset( $errors[ $sid ] ) ? ' sqf-has-error' : '' ) . '">';
		echo '<label for="' . esc_attr( $sid ) . '">Subjects' . ( $subjects_required ? '' : ' <span class="sqf-req-note">(optional)</span>' ) . '</label>';
		self::error_text( $sid, $errors );
		echo '<textarea id="' . esc_attr( $sid ) . '" name="' . esc_attr( $name . '[subjects]' ) . '" rows="2" maxlength="500"' . self::described( $sid, $errors ) . '>' . esc_textarea( self::value( $v, 'subjects' ) ) . '</textarea></div>';
		echo '</div>';
		self::proof_input(
			$proof_input,
			'Mark sheet / certificate',
			'One file: PDF, JPG or PNG, up to 5 MB. Put all pages in one PDF, or one clear photo.',
			'always' === $req ? '' : 'if you fill in this qualification',
			$errors
		);
		echo '</fieldset>';
	}

	private static function sub_input( $name, $key, $row_id, $label, array $values, array $errors, array $opts ) {
		$id = $row_id . '-' . $key;
		echo '<div class="sqf-field' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		echo '<label for="' . esc_attr( $id ) . '">' . esc_html( $label ) . '</label>';
		self::error_text( $id, $errors );
		$attrs = '';
		foreach ( array( 'inputmode', 'maxlength', 'placeholder' ) as $attr ) {
			if ( isset( $opts[ $attr ] ) ) {
				$attrs .= ' ' . $attr . '="' . esc_attr( (string) $opts[ $attr ] ) . '"';
			}
		}
		$type  = isset( $opts['type'] ) ? $opts['type'] : 'text';
		$class = isset( $opts['class'] ) ? ' class="' . esc_attr( $opts['class'] ) . '"' : '';
		echo '<input type="' . esc_attr( $type ) . '" id="' . esc_attr( $id ) . '" name="' . esc_attr( $name . '[' . $key . ']' ) . '" value="' . esc_attr( self::value( $values, $key ) ) . '"' . $class . $attrs . self::described( $id, $errors ) . '>';
		echo '</div>';
	}

	private static function experience_row( $i, array $values, array $errors ) {
		$id   = 'sqf-exp-' . $i;
		$name = 'exp[' . $i . ']';
		echo '<fieldset class="sqf-row sqf-exp" data-sqf-exp><legend>Experience ' . ( $i + 1 ) . '</legend><div class="sqf-grid">';
		self::sub_input( $name, 'designation', $id, 'Designation', $values, $errors, array( 'maxlength' => 140 ) );
		self::sub_input( $name, 'organisation', $id, 'Organisation', $values, $errors, array( 'maxlength' => 140 ) );
		self::sub_input( $name, 'post_held', $id, 'Post held', $values, $errors, array( 'maxlength' => 140 ) );
		self::sub_input( $name, 'from', $id, 'From (YYYY-MM)', $values, $errors, array( 'type' => 'month', 'maxlength' => 7, 'class' => 'sqf-short' ) );
		self::sub_input( $name, 'to', $id, 'To (YYYY-MM)', $values, $errors, array( 'type' => 'month', 'maxlength' => 7, 'class' => 'sqf-short' ) );
		echo '</div>';
		self::checkbox( 'current', 'I currently work here', array(), $errors, $id . '-current', $name . '[current]', '1' === self::value( $values, 'current' ) );
		self::proof_input(
			'proof_exp_' . $i,
			'Proof of this job',
			'One file: experience or relieving letter, offer or appointment letter, salary slip, or employee ID card. PDF, JPG or PNG, up to 5 MB. You may cover your bank account number.',
			'if you fill in this job',
			$errors
		);
		echo '<p class="sqf-row-total" data-sqf-row-total aria-live="polite"></p>';
		echo '</fieldset>';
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

	/**
	 * The proof upload under a qualification or job. Required for every row
	 * that is filled in; $when says so next to the asterisk ("" for rows that
	 * are always required).
	 */
	private static function proof_input( $name, $label, $hint, $when, array $errors ) {
		$id     = 'sqf-' . $name;
		$accept = array( '.pdf', 'application/pdf', '.jpg', '.jpeg', 'image/jpeg', '.png', 'image/png' );
		echo '<div class="sqf-field sqf-proof' . ( isset( $errors[ $id ] ) ? ' sqf-has-error' : '' ) . '">';
		echo '<label for="' . esc_attr( $id ) . '">' . esc_html( $label ) . ' <span class="sqf-req">' . self::req_inner( true, $when ) . '</span></label>'; // phpcs:ignore -- req_inner escapes the note.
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
