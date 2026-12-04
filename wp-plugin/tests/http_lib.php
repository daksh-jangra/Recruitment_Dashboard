<?php
/**
 * Shared helpers for tests that submit the real form over HTTP inside the
 * WordPress container (http.php, e2e_submit.php). Fake data only.
 * Needs ABSPATH defined and lib.php loaded; SQF_PAGE_ID names the form page.
 */

$page_id = getenv( 'SQF_PAGE_ID' );
if ( ! $page_id || ! ctype_digit( $page_id ) ) {
	fwrite( STDERR, "SQF_PAGE_ID is not set; use run.sh\n" );
	exit( 2 );
}
const OUTBOX = '/var/sqf-outbox';
const DEBUG_LOG = '/var/log/wordpress/debug.log';
$page_url = 'http://localhost:8080/?page_id=' . $page_id;

/** HTTP request inside the container; localhost:8080 is mapped to port 80. */
function http( $method, $url, $fields = null ) {
	$ch = curl_init( $url );
	curl_setopt_array(
		$ch,
		array(
			CURLOPT_CUSTOMREQUEST  => $method,
			CURLOPT_RETURNTRANSFER => true,
			CURLOPT_HEADER         => true,
			CURLOPT_FOLLOWLOCATION => false,
			CURLOPT_CONNECT_TO     => array( 'localhost:8080:localhost:80' ),
			CURLOPT_TIMEOUT        => 60,
		)
	);
	if ( null !== $fields ) {
		curl_setopt( $ch, CURLOPT_POSTFIELDS, $fields );
	}
	$raw    = curl_exec( $ch );
	$status = curl_getinfo( $ch, CURLINFO_RESPONSE_CODE );
	$hsize  = curl_getinfo( $ch, CURLINFO_HEADER_SIZE );
	curl_close( $ch );
	$headers = substr( (string) $raw, 0, $hsize );
	preg_match( '/^Location:\s*(\S+)/mi', $headers, $m );
	return array(
		'status'   => $status,
		'headers'  => $headers,
		'body'     => substr( (string) $raw, $hsize ),
		'location' => isset( $m[1] ) ? html_entity_decode( $m[1] ) : null,
	);
}

/** Loads the form; returns its signed token and action URL. */
function load_form() {
	global $page_url;
	$r = http( 'GET', $page_url );
	preg_match( '/name="sqf_token" value="([^"]+)"/', $r['body'], $t );
	preg_match( '/<form class="sqf-form"[^>]*action="([^"]+)"/', $r['body'], $a );
	return array(
		'response' => $r,
		'token'    => $t[1] ?? null,
		'action'   => isset( $a[1] ) ? html_entity_decode( $a[1] ) : null,
	);
}

/** Flattens nested arrays into multipart field names like q[class_x][board]. */
function flatten( array $data, $prefix = '' ) {
	$out = array();
	foreach ( $data as $key => $value ) {
		$name = '' === $prefix ? (string) $key : $prefix . '[' . $key . ']';
		if ( is_array( $value ) ) {
			$out += flatten( $value, $name );
		} else {
			$out[ $name ] = (string) $value;
		}
	}
	return $out;
}

function standard_files( $academic = true ) {
	$files = array(
		'doc_cv'    => array( fixture_write( 'cv.pdf', fake_pdf() ), 'Asha CV.pdf' ),
		'doc_photo' => array( fixture_write( 'photo.jpg', fake_jpeg() ), 'photo.jpg' ),
	);
	// One proof under each row fake_application() fills in (form-spec-2026-12-03).
	$files['proof_q_class_x']    = array( fixture_write( 'x.png', fake_png() ), 'class10.png' );
	$files['proof_q_class_xii']  = array( fixture_write( 'xii.pdf', fake_pdf() ), 'class12.pdf' );
	$files['proof_q_graduation'] = array( fixture_write( 'grad.pdf', fake_pdf() ), 'degree.pdf' );
	$files['proof_exp_0']        = array( fixture_write( 'job1.pdf', fake_pdf() ), 'relieving.pdf' );
	$files['proof_exp_1']        = array( fixture_write( 'job2.jpg', fake_jpeg() ), 'id-card.jpg' );
	if ( $academic ) {
		$files['proof_q_bed']  = array( fixture_write( 'bed.pdf', fake_pdf() ), 'bed.pdf' );
		$files['proof_q_ctet'] = array( fixture_write( 'ctet.pdf', fake_pdf() ), 'ctet.pdf' );
	}
	return $files;
}

/** Submits an application. $files: input => [path, filename]. */
function submit( array $app, array $files, $token = null, array $extra = array() ) {
	$form   = load_form();
	$token  = $token ?: $form['token'];
	$fields = flatten( $app );
	$fields['sqf_token'] = $token;
	$fields['sig_data']  = fake_signature_data_url();
	$fields['website']   = '';
	foreach ( $extra as $k => $v ) {
		$fields[ $k ] = $v;
	}
	foreach ( $files as $input => list( $path, $name ) ) {
		// Browser-supplied type is deliberately wrong: the server must not trust it.
		$fields[ $input ] = new CURLFile( $path, 'text/plain', $name );
	}
	$r          = http( 'POST', $form['action'], $fields );
	$r['token'] = $token;
	return $r;
}

function submissions() {
	return glob( OUTBOX . '/submissions/*', GLOB_ONLYDIR ) ?: array();
}

function reference_in( $body ) {
	return preg_match( '/SQF-[0-9]{6}-[0-9A-HJKMNP-TV-Z]{6}/', $body, $m ) ? $m[0] : null;
}

function follow( array $r ) {
	return $r['location'] ? http( 'GET', $r['location'] ) : null;
}
