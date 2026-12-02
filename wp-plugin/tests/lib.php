<?php
/**
 * Minimal test helpers and fake-data fixtures. CLI only; never deployed.
 * All applicant data here is fictional.
 */

if ( PHP_SAPI !== 'cli' ) {
	exit( 1 );
}

$GLOBALS['sqf_results'] = array( 'pass' => 0, 'fail' => 0, 'failures' => array() );

function t_ok( $condition, $name, $detail = '' ) {
	if ( $condition ) {
		$GLOBALS['sqf_results']['pass']++;
		echo "  PASS  {$name}\n";
	} else {
		$GLOBALS['sqf_results']['fail']++;
		$GLOBALS['sqf_results']['failures'][] = $name;
		echo "  FAIL  {$name}" . ( '' !== $detail ? "\n        {$detail}" : '' ) . "\n";
	}
}

function t_eq( $actual, $expected, $name ) {
	t_ok( $actual === $expected, $name, 'expected ' . var_export( $expected, true ) . ', got ' . var_export( $actual, true ) );
}

function t_section( $title ) {
	echo "\n== {$title}\n";
}

function t_finish() {
	$r = $GLOBALS['sqf_results'];
	echo "\n{$r['pass']} passed, {$r['fail']} failed\n";
	foreach ( $r['failures'] as $failure ) {
		echo "  - {$failure}\n";
	}
	exit( $r['fail'] ? 1 : 0 );
}

/** A complete, valid fake application for an academic post. */
function fake_application( array $overrides = array() ) {
	$base = array(
		'job'                => 'tgt-math',
		'full_name'          => 'Asha Testkumari',
		'dob'                => '1994-05-17',
		'parent_name'        => 'Ravi Testkumar',
		'mobile'             => '+91 98765 43210',
		'email'              => 'asha.test@example.test',
		'email_confirm'      => 'Asha.Test@EXAMPLE.test',
		'addr1'              => '12 Fake Street',
		'addr2'              => 'Sample Nagar',
		'city'               => 'Testpur',
		'state'              => 'Haryana',
		'pin'                => '122001',
		'q'                  => array(
			'class_x'         => array( 'board' => 'CBSE', 'year' => '2010', 'grade' => '88%', 'subjects' => '' ),
			'class_xii'       => array( 'board' => 'CBSE', 'year' => '2012', 'grade' => '82.5', 'subjects' => 'Physics, Chemistry, Mathematics' ),
			'graduation'      => array( 'name' => 'B.Sc. Mathematics', 'board' => 'University of Testing', 'year' => '2015', 'grade' => '8.2/10', 'subjects' => 'Mathematics, Physics' ),
			'post_graduation' => array( 'name' => '', 'board' => '', 'year' => '', 'grade' => '', 'subjects' => '' ),
			'bed'             => array( 'name' => 'B.Ed.', 'board' => 'Test College of Education', 'year' => '2017', 'grade' => 'First Division', 'subjects' => 'Mathematics pedagogy' ),
			'ctet'            => array( 'board' => 'CBSE', 'year' => '2018', 'grade' => 'Qualified', 'subjects' => 'Paper II — Mathematics & Science' ),
		),
		'qa'                 => array(),
		'fresher'            => '',
		'exp'                => array(
			array( 'designation' => 'TGT', 'organisation' => 'Sample Public School', 'post_held' => 'TGT — Mathematics', 'from' => '2018-06', 'to' => '2021-05' ),
			array( 'designation' => 'Senior Teacher', 'organisation' => 'Example Academy', 'post_held' => 'Mathematics', 'from' => '2021-06', 'to' => '', 'current' => '1' ),
		),
		'current_ctc'        => '4.5',
		'expected_ctc'       => ' 5.4 ',
		'notice_period'      => '30 days',
		'declaration_accept' => '1',
		'typed_name'         => 'asha  testkumari',
		'talent_pool'        => '1',
	);
	return array_replace_recursive( $base, $overrides );
}

// --- Fixture files ---------------------------------------------------------

function fixture_dir() {
	static $dir = null;
	if ( null === $dir ) {
		$dir = sys_get_temp_dir() . '/sqf-fixtures-' . bin2hex( random_bytes( 4 ) );
		mkdir( $dir, 0700 );
		register_shutdown_function(
			static function () use ( $dir ) {
				foreach ( glob( $dir . '/*' ) as $f ) {
					unlink( $f );
				}
				@rmdir( $dir );
			}
		);
	}
	return $dir;
}

function fixture_write( $name, $content ) {
	$path = fixture_dir() . '/' . $name;
	file_put_contents( $path, $content );
	return $path;
}

/**
 * A small, complete one-page PDF (fake CV), with the cross-reference table and
 * `startxref` that real PDF writers produce and the dashboard's PDF reader
 * needs. Offsets are zero-padded, so the length grows only with $extra_bytes.
 */
function fake_pdf( $extra_bytes = 0, $encrypted = false ) {
	$objects = array(
		'<< /Type /Catalog /Pages 2 0 R >>',
		'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
		'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>',
	);
	$pdf     = "%PDF-1.4\n";
	$offsets = array();
	foreach ( $objects as $i => $body ) {
		$offsets[] = strlen( $pdf );
		$pdf      .= ( $i + 1 ) . " 0 obj {$body} endobj\n";
	}
	if ( $extra_bytes > 0 ) {
		$pdf .= '% ' . str_repeat( 'x', $extra_bytes ) . "\n";
	}
	$xref = strlen( $pdf );
	$pdf .= 'xref' . "\n" . '0 ' . ( count( $objects ) + 1 ) . "\n" . "0000000000 65535 f \n";
	foreach ( $offsets as $offset ) {
		$pdf .= sprintf( "%010d 00000 n \n", $offset );
	}
	$pdf .= 'trailer << /Size ' . ( count( $objects ) + 1 ) . ' /Root 1 0 R' . ( $encrypted ? ' /Encrypt 4 0 R' : '' ) . " >>\n";
	$pdf .= sprintf( "startxref\n%010d\n%%%%EOF\n", $xref );
	return $pdf;
}

/** The same PDF cut off part-way, as an interrupted download or copy leaves it. */
function truncated_pdf() {
	$pdf = fake_pdf( 2000 );
	return substr( $pdf, 0, intdiv( strlen( $pdf ), 2 ) );
}

/** Pads a fake PDF to exactly $bytes bytes. */
function fake_pdf_of_size( $bytes ) {
	$base = strlen( fake_pdf( 1 ) );
	return fake_pdf( 1 + ( $bytes - $base ) );
}

function fake_png( $ink = true, $w = 300, $h = 100 ) {
	$im    = imagecreatetruecolor( $w, $h );
	$white = imagecolorallocate( $im, 255, 255, 255 );
	imagefilledrectangle( $im, 0, 0, $w, $h, $white );
	if ( $ink ) {
		$black = imagecolorallocate( $im, 0, 0, 0 );
		imagesetthickness( $im, 3 );
		imageline( $im, 20, 70, 120, 30, $black );
		imageline( $im, 120, 30, 220, 75, $black );
	}
	ob_start();
	imagepng( $im );
	imagedestroy( $im );
	return ob_get_clean();
}

function fake_jpeg() {
	$im = imagecreatetruecolor( 120, 160 );
	imagefilledrectangle( $im, 0, 0, 120, 160, imagecolorallocate( $im, 180, 200, 220 ) );
	ob_start();
	imagejpeg( $im, null, 85 );
	imagedestroy( $im );
	return ob_get_clean();
}

function fake_signature_data_url( $ink = true ) {
	return 'data:image/png;base64,' . base64_encode( fake_png( $ink, 600, 200 ) );
}

/** $_FILES-style entry for a file on disk. */
function files_entry( $path, $name, $error = UPLOAD_ERR_OK ) {
	return array(
		'name'     => $name,
		'type'     => 'application/octet-stream',
		'tmp_name' => $path,
		'error'    => $error,
		'size'     => is_file( $path ) ? filesize( $path ) : 0,
	);
}
