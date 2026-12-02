<?php
/**
 * Submits one fake application through the real form on the local site and
 * prints what was stored, as JSON, for e2e/test_wp_to_dashboard.py.
 * Prints no applicant data: only status, reference, UUID, token and each
 * stored file's slot, size and SHA-256.
 *
 * Usage (inside the WordPress container, as root so it can read the outbox):
 *   SQF_PAGE_ID=5 php /opt/sqf-tests/e2e_submit.php '{"email":"x@example.test"}'
 *   ... '{"email":"x@example.test","token":"<token from an earlier run>"}'
 */

define( 'ABSPATH', '/var/www/html/' );
require __DIR__ . '/lib.php';
require __DIR__ . '/http_lib.php';

$args  = json_decode( $argv[1] ?? '{}', true );
$email = (string) ( $args['email'] ?? '' );
if ( ! preg_match( '/^[a-z0-9.]+@example\.test$/', $email ) ) {
	fwrite( STDERR, "email must be a fake @example.test address\n" );
	exit( 2 );
}

$app = fake_application( array( 'email' => $email, 'email_confirm' => $email ) );
$r   = submit( $app, standard_files( true ), $args['token'] ?? null );

$out = array(
	'http_status' => $r['status'],
	'token'       => $r['token'],
	'uuid'        => explode( '.', (string) $r['token'] )[0],
	'reference'   => null,
	'stored'      => false,
	'files'       => array(),
);
if ( 303 === $r['status'] && $r['location'] ) {
	$out['reference'] = reference_in( (string) ( follow( $r )['body'] ?? '' ) );
}
$json = OUTBOX . '/submissions/' . $out['uuid'] . '/submission.json';
if ( SQF_Security_uuid_ok( $out['uuid'] ) && is_file( $json ) ) {
	$record         = json_decode( (string) file_get_contents( $json ), true );
	$out['stored']  = true;
	$out['stored_reference'] = $record['reference'] ?? null;
	foreach ( $record['files'] ?? array() as $f ) {
		$out['files'][] = array( 'slot' => $f['slot'], 'size' => $f['size'], 'sha256' => $f['sha256'] );
	}
}
echo json_encode( $out ), "\n";

function SQF_Security_uuid_ok( $uuid ) {
	return (bool) preg_match( '/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/', $uuid );
}
