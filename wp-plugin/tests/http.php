<?php
/**
 * End-to-end security tests against the running local site. Submits real
 * multipart requests, then inspects the private outbox and the debug log.
 * Fake data only. Run through wp-plugin/tests/run.sh, which prepares the page
 * and resets local test state first.
 */

define( 'ABSPATH', '/var/www/html/' );
require __DIR__ . '/lib.php';

require __DIR__ . '/http_lib.php';

// =============================================================================
t_section( 'Form page' );
$form = load_form();
$r    = $form['response'];
t_eq( $r['status'], 200, 'form page loads' );
t_ok( (bool) $form['token'], 'form carries a signed token' );
t_ok( (bool) preg_match( '/^Cache-Control:.*no-cache/mi', $r['headers'] ), 'form page is sent with no-cache headers' );
t_ok( ! preg_match( '/<(input|select|textarea)[^>]+(name|id)="[^"]*aadhaar/i', $r['body'] ), 'no Aadhaar field anywhere in the form' );
t_ok( false !== stripos( $r['body'], 'Do not upload your Aadhaar' ), 'applicants are told not to upload Aadhaar' );
t_ok( false === stripos( $r['headers'], 'X-Powered-By' ), 'PHP version not disclosed in headers' );
// Hardening review 2026-12-07: no other site may show the form in a frame.
t_ok( (bool) preg_match( '/^X-Frame-Options:\s*SAMEORIGIN\s*$/mi', $r['headers'] ), 'form page may only be framed by this site (X-Frame-Options)' );
t_ok( (bool) preg_match( "/^Content-Security-Policy:\s*frame-ancestors 'self'\s*$/mi", $r['headers'] ), 'form page may only be framed by this site (CSP frame-ancestors)' );
t_ok( (bool) preg_match( '/^X-Content-Type-Options:\s*nosniff\s*$/mi', $r['headers'] ), 'form page tells browsers not to guess file types' );
$second = load_form();
t_ok( $second['token'] !== $form['token'], 'each page load gets a different token' );

// =============================================================================
t_section( 'Form page: positions' );
t_eq( preg_match_all( '/<option value="[a-z0-9-]+" data-category=/', $r['body'] ), 64, 'drop-down offers the 64 live posts' );
t_eq( preg_match_all( '/<optgroup label="(Academics|Sports|Operations|Technology)">/', $r['body'] ), 4, 'posts are grouped under 4 headings' );
preg_match( '#<select id="sqf-job".*?</select>#s', $r['body'], $job_select );
t_ok( isset( $job_select[0] ) && false === stripos( $job_select[0], 'SAMPLE' ), 'no SAMPLE posts in the drop-down' );
$pre = http( 'GET', $page_url . '&job=assistant-coach-boxing' );
t_ok( (bool) preg_match( '/<option value="assistant-coach-boxing"[^>]* selected>/', $pre['body'] ), 'an Apply link with ?job= preselects the post' );
t_ok( false !== strpos( $pre['body'], 'Age limit for this post: 18 to 39 years.' ), 'the age limit is shown for a preselected post' );

t_section( 'Form page: labels and headings (checkpoint 4 fixes)' );
t_ok( preg_match_all( '#<legend><h2 class="sqf-section-title">#', $r['body'] ) >= 8, 'every form section title is a real heading (F6)' );
t_ok( false !== strpos( $r['body'], 'Current CTC (LPA)' ) && false === strpos( $r['body'], 'Expected CTC' ), 'current CTC asked in LPA; expected CTC gone (2026-12-09)' );
t_ok( (bool) preg_match( '/id="sqf-current_ctc"[^>]*inputmode="decimal"|inputmode="decimal"[^>]*id="sqf-current_ctc"/', $r['body'] ), 'CTC opens the number keypad with a decimal point' );
t_ok( (bool) preg_match( '/<label for="sqf-current_ctc">[^<]*<span class="sqf-req" data-req="employed"><\/span>/', $r['body'] ), 'current CTC starts without an asterisk (optional) before any job is marked current (F2)' );
t_ok( false !== strpos( $r['body'], '<table class="sqf-table sqf-edu">' ) && false !== strpos( $r['body'], '<th scope="col">Year of passing</th>' ), 'qualifications are one table with a "Year of passing" column' );
t_ok( false !== strpos( $r['body'], '<table class="sqf-table sqf-work">' ) && false === strpos( $r['body'], 'Post held' ), 'work experience is one table without "Post held"' );
t_eq( preg_match_all( '/<tr class="sqf-exp-row" data-sqf-exp>/', $r['body'] ), 2, 'two job rows shown without the script' );
t_eq( preg_match_all( '/data-sqf-exp data-sqf-extra>/', $r['body'] ), 8, 'eight more job rows behind "+ Add experience"' );
t_ok( false === strpos( $r['body'], 'sqf-typed_name' ), 'no "Type your full name" box in the declaration' );
t_ok( (bool) preg_match( '/<select id="sqf-q-class_x-year" name="q\[class_x\]\[year\]"/', $r['body'] ), 'year of passing is a list' );
t_ok( false !== strpos( $r['body'], '<p class="sqf-required-note">Fields marked <span class="sqf-star">*</span> are required.</p>' ), 'the form explains that * means required' );
t_ok( false === strpos( $r['body'], '(required)' ), 'no "(required)" words left; asterisks are used instead' );
t_ok( ! preg_match( '/\x{2014}|&mdash;|&#8212;/u', $r['body'] ), 'the form shows no long em dashes' );
t_ok( false === strpos( $r['body'], 'DRAFT' ) && false !== strpos( $r['body'], 'To ask for your data to be deleted, contact our HR team.</p>' ), 'privacy note shown without the DRAFT label (removed 2026-12-16)' );
t_ok( false !== strpos( $r['body'], '>Head Coach - Archery</option>' ), 'job titles show a normal dash, even on a block theme that prettifies dashes' );
t_ok( false === strpos( $r['body'], 'mark sheets (file 2)' ) && false === strpos( $r['body'], 'name="doc_experience_1"' ), 'the old Documents-section mark sheet and experience letter boxes are gone' );
t_eq( preg_match_all( '/<input type="file"[^>]*name="proof_(q_|qa_|exp_)/', $r['body'] ), 21, 'one proof upload under each qualification (6 + 5 extra) and each job (10)' );
t_ok( substr_count( $r['body'], '(optional)' ) === preg_match_all( '/-subjects">(Stream|Paper) \(optional\)</', $r['body'] ), '"(optional)" appears only on the Stream and Paper boxes' );
t_ok( (bool) preg_match( '/<label for="sqf-full_name">[^<]*<span class="sqf-req" data-req="always"><span class="sqf-star" aria-hidden="true">\*<\/span><span class="sqf-sr">required<\/span><\/span><\/label>/', $r['body'] ), 'a required field has a red asterisk, read as "required" by screen readers' );
t_ok( (bool) preg_match( '/Post graduation <span class="sqf-req" data-req="pg"><span class="sqf-star" aria-hidden="true">\*<\/span><span class="sqf-sr">required<\/span> <span class="sqf-req-note">for some posts<\/span>/', $r['body'] ), 'post graduation says which posts need it (until JavaScript applies the chosen post)' );
t_ok( (bool) preg_match( '/<label for="sqf-declaration_accept">I accept the declaration above <span class="sqf-req" data-req="always"><span class="sqf-star" aria-hidden="true">\*<\/span><span class="sqf-sr">required<\/span>/', $r['body'] ), 'the declaration checkbox has an asterisk' );
t_ok( (bool) preg_match( '/<label for="sqf-talent_pool">[^<]*<\/label>/', $r['body'] ), 'the talent-pool checkbox (optional) has no mark' );
$bad_ctc = submit( fake_application( array( 'current_ctc' => '6 LPA' ) ), standard_files() );
t_eq( $bad_ctc['status'], 200, '"6 LPA" re-shows the form with an error' );
t_ok( false !== strpos( $bad_ctc['body'], 'as a number in lakhs per year' ), 'the error explains the LPA format' );
t_ok( (bool) preg_match( '/^X-Frame-Options:\s*SAMEORIGIN\s*$/mi', $bad_ctc['headers'] ), 'a submitted form with errors may only be framed by this site' );
t_ok( (bool) preg_match( '/<label for="sqf-current_ctc">[^<]*<span class="sqf-req" data-req="employed"><span class="sqf-star" aria-hidden="true">\*<\/span><span class="sqf-sr">required<\/span>/', $bad_ctc['body'] ), 'current CTC shows a red asterisk when a job is marked current (F2)' );
t_ok( (bool) preg_match( '/<title>Error: /', $bad_ctc['body'] ), 'page title starts with "Error:" when there are errors (F10)' );
t_ok( ! preg_match( '/<title>(Error|Application submitted)/', $r['body'] ), 'plain form page title is unchanged (F10)' );
t_ok( (bool) preg_match( '/<title>[^<]* &#0?45; [^<]*<\/title>/', $r['body'] ) && ! preg_match( '/<title>[^<]*(&#821[12];|\xE2\x80[\x93\x94])/', $r['body'] ), 'form page title uses a plain "-", no long dash (2026-12-07)' );
$expired = http( 'GET', $page_url . ( false === strpos( $page_url, '?' ) ? '?' : '&' ) . 'sqf_done=' . str_repeat( 'ab', 16 ) );
t_ok( (bool) preg_match( '/<title>Confirmation expired: /', $expired['body'] ) && false !== strpos( $expired['body'], 'confirmation page has expired' ), 'unknown confirmation link says it has expired (title and page)' );

// =============================================================================
t_section( 'Valid submission' );
$before = count( submissions() );
$valid  = submit( fake_application(), standard_files() );
t_eq( $valid['status'], 303, 'valid application redirects (Post/Redirect/Get)' );
t_ok( $valid['location'] && false !== strpos( $valid['location'], 'sqf_done=' ), 'redirect goes to the confirmation URL' );
t_ok( $valid['location'] && ! preg_match( '/SQF-|example\.test|Asha/i', $valid['location'] ), 'confirmation URL contains no reference or personal data' );
$confirm   = follow( $valid );
$reference = reference_in( $confirm['body'] ?? '' );
t_ok( (bool) $reference, 'confirmation page shows a reference number' );
t_ok( false !== strpos( $confirm['body'], 'TGT (Math)' ), 'confirmation names the position' );
t_ok( ! preg_match( '/Testkumari|example\.test|98765|1994/', $confirm['body'] ), 'confirmation does not repeat personal details' );
t_ok( (bool) preg_match( '/at [0-9]{2}:[0-9]{2} IST/', $confirm['body'] ), 'confirmation shows the time in IST' );
$again = follow( $valid );
t_eq( reference_in( $again['body'] ?? '' ), $reference, 'refreshing the confirmation shows the same reference (kept 30 minutes)' );
t_ok( (bool) preg_match( '/<title>Application submitted: /', $confirm['body'] ), 'confirmation page title starts with "Application submitted" (F10)' );
t_eq( count( submissions() ), $before + 1, 'exactly one outbox entry created' );

$dirs   = submissions();
$latest = null;
foreach ( $dirs as $dir ) {
	$meta = json_decode( (string) file_get_contents( $dir . '/meta.json' ), true );
	if ( ( $meta['reference'] ?? '' ) === $reference ) {
		$latest = $dir;
	}
}
t_ok( null !== $latest, 'outbox entry matches the reference shown' );
if ( $latest ) {
	$record = json_decode( file_get_contents( $latest . '/submission.json' ), true );
	t_eq( substr( sprintf( '%o', fileperms( $latest ) ), -4 ), '0700', 'submission folder is 0700' );
	t_eq( substr( sprintf( '%o', fileperms( $latest . '/submission.json' ) ), -4 ), '0600', 'submission.json is 0600' );
	t_eq( posix_getpwuid( fileowner( $latest . '/submission.json' ) )['name'], 'www-data', 'files owned by the web server user' );
	t_eq( $record['submitted_ip'], '127.0.0.1', 'submitting IP recorded' );
	t_ok( (bool) preg_match( '/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/', $record['submitted_at'] ), 'submission time recorded in UTC' );
	t_eq( $record['declaration']['version'], 'decl-2026-12-v1', 'declaration version recorded' );
	t_eq( count( $record['files'] ), 10, 'CV, photo, 5 qualification proofs, 2 job proofs and signature stored' );
	t_eq( $record['form_version'] ?? null, 'form-spec-2026-12-09', 'new form version recorded' );
	$mimes = array_column( $record['files'], 'mime', 'slot' );
	t_eq( $mimes['doc_cv'] ?? null, 'application/pdf', 'stored type comes from content, not the browser' );
	t_ok( false === stripos( file_get_contents( $latest . '/submission.json' ), 'aadhaar' ), 'no Aadhaar in the stored record' );
	t_eq( $record['files'][0]['original_name'], 'Asha CV.pdf', 'original filename kept only as metadata' );
}

t_section( 'Duplicates and shared tokens' );
$count = count( submissions() );
$dup   = submit( fake_application(), standard_files(), $valid['token'] );
$dup_c = follow( $dup );
t_eq( reference_in( $dup_c['body'] ?? '' ), $reference, 'same token + same applicant shows the original reference' );
t_eq( count( submissions() ), $count, 'duplicate creates no new outbox entry' );
$other = fake_application( array( 'email' => 'other.person@example.test', 'email_confirm' => 'other.person@example.test', 'full_name' => 'Other Person' ) );
$shared = submit( $other, standard_files(), $valid['token'] );
$shared_ref = reference_in( follow( $shared )['body'] ?? '' );
t_ok( $shared_ref && $shared_ref !== $reference, 'a different applicant reusing a token (e.g. cached page) gets their own reference' );
t_eq( count( submissions() ), $count + 1, 'and their own outbox entry' );

// =============================================================================
t_section( 'Rejected submissions store nothing' );
function expect_rejected( $name, array $r, $message_fragment ) {
	t_eq( $r['status'], 200, $name . ': page re-shown (no redirect)' );
	t_ok( false !== strpos( $r['body'], 'sqf-error-summary' ), $name . ': error summary shown' );
	t_ok( false !== strpos( html_entity_decode( $r['body'], ENT_QUOTES ), $message_fragment ), $name . ': expected message shown', 'looked for: ' . $message_fragment );
}
$count = count( submissions() );

$r = submit( fake_application( array( 'mobile' => '12345', 'pin' => '000000' ) ), standard_files() );
expect_rejected( 'invalid fields', $r, 'Enter a 10-digit Indian mobile number' );
t_ok( false !== strpos( $r['body'], 'value="12 Fake Street"' ), 'invalid fields: typed values are kept' );
t_ok( false !== strpos( $r['body'], 'href="#sqf-mobile"' ), 'invalid fields: summary links to the field' );
t_ok( (bool) preg_match( '/id="sqf-mobile"[^>]*aria-invalid="true"/', $r['body'] ) || (bool) preg_match( '/aria-invalid="true"[^>]*id="sqf-mobile"/', $r['body'] ) || false !== strpos( $r['body'], 'aria-describedby="sqf-mobile-hint sqf-mobile-error" aria-invalid="true"' ), 'invalid fields: field marked aria-invalid' );

$xss = '"><script>alert(1)</script>';
$r   = submit( fake_application( array( 'addr1' => $xss, 'city' => $xss ) ), standard_files() );
t_ok( false === strpos( $r['body'], '<script>alert(1)</script>' ), 'HTML in input is never reflected unescaped' );
t_ok( false !== strpos( $r['body'], '&lt;script&gt;' ), 'HTML in input is shown escaped' );

$r = submit( fake_application(), standard_files(), substr( $form['token'], 0, -1 ) . ( '0' === substr( $form['token'], -1 ) ? '1' : '0' ) );
expect_rejected( 'tampered token', $r, 'This form has expired' );
$r = submit( fake_application(), standard_files(), 'not-a-token' );
expect_rejected( 'garbage token', $r, 'This form has expired' );

$r = submit( fake_application( array( 'job' => 'closed-test' ) ), standard_files() );
expect_rejected( 'position not offered', $r, 'Select the position' );

$files           = standard_files();
$files['doc_cv'] = array( fixture_write( 'evil.pdf', "<html><body><script>alert(1)</script></body></html>" ), 'cv.pdf' );
expect_rejected( 'HTML disguised as PDF', submit( fake_application(), $files ), 'The file for CV / résumé must be a PDF file' );
$files['doc_cv'] = array( fixture_write( 'shell.pdf', fake_pdf() ), 'shell.php' );
expect_rejected( '.php upload', submit( fake_application(), $files ), 'The file for CV / résumé must be a PDF file' );
$files['doc_cv'] = array( fixture_write( 'big.pdf', fake_pdf_of_size( 5000001 ) ), 'cv.pdf' );
expect_rejected( 'file over 5 MB', submit( fake_application(), $files ), 'larger than 5 MB' );
$files['doc_cv'] = array( fixture_write( 'enc.pdf', fake_pdf( 0, true ) ), 'cv.pdf' );
expect_rejected( 'password-protected PDF', submit( fake_application(), $files ), 'password-protected' );
$files = standard_files();
unset( $files['doc_photo'] );
expect_rejected( 'missing photo', submit( fake_application(), $files ), 'Upload your recent photograph' );

$r = submit( fake_application(), standard_files(), null, array( 'sig_data' => fake_signature_data_url( false ) ) );
expect_rejected( 'blank signature', $r, 'Add your signature' );

$huge = array( 'doc_cv' => array( fixture_write( 'huge.pdf', fake_pdf_of_size( 47500000 ) ), 'cv.pdf' ) );
$r    = submit( fake_application(), $huge );
expect_rejected( 'request over post_max_size (45M)', $r, 'Your files are too large in total' );

t_eq( count( submissions() ), $count, 'none of the rejected submissions reached the outbox' );

t_section( 'Honeypot' );
$count = count( submissions() );
$r     = submit( fake_application(), standard_files(), null, array( 'website' => 'http://spam.example' ) );
t_eq( $r['status'], 303, 'honeypot submission gets a normal-looking redirect' );
t_ok( null === reference_in( follow( $r )['body'] ?? '' ), 'honeypot submission gets no reference' );
t_eq( count( submissions() ), $count, 'honeypot submission is not stored' );

// =============================================================================
t_section( 'Teaching sections for a non-teaching post' );
$sports = fake_application( array( 'job' => 'coach-badminton', 'email' => 'coach@example.test', 'email_confirm' => 'coach@example.test' ) );
$files  = standard_files( false );
$files['proof_q_bed'] = array( fixture_write( 'bed2.pdf', fake_pdf() ), 'bed.pdf' );
$r      = submit( $sports, $files );
$ref    = reference_in( follow( $r )['body'] ?? '' );
t_ok( (bool) $ref, 'sports application accepted' );
foreach ( submissions() as $dir ) {
	$meta = json_decode( (string) file_get_contents( $dir . '/meta.json' ), true );
	if ( ( $meta['reference'] ?? '' ) === $ref ) {
		$record = json_decode( file_get_contents( $dir . '/submission.json' ), true );
		$levels = array_column( $record['qualifications'], 'level' );
		t_ok( ! in_array( 'bed', $levels, true ) && ! in_array( 'ctet', $levels, true ), 'B.Ed./CTET answers sent for a sports post are discarded' );
		t_ok( ! in_array( 'proof_bed', array_column( $record['files'], 'slot' ), true ), 'B.Ed./CTET file sent for a sports post is discarded' );
		t_eq( count( glob( $dir . '/files/*' ) ), count( $record['files'] ), 'no unrecorded files in the submission folder' );
	}
}

// =============================================================================
t_section( 'Rate limit' );
// Review 2026-12-04: 8 applications sent at the same moment. The count is
// checked and taken under a lock, so no more than 5 can get through.
$multi   = curl_multi_init();
$handles = array();
for ( $i = 0; $i < 8; $i++ ) {
	$form   = load_form();
	$app    = fake_application( array( 'email' => "burst{$i}@example.test", 'email_confirm' => "burst{$i}@example.test" ) );
	$fields = flatten( $app );
	$fields['sqf_token'] = $form['token'];
	$fields['sig_data']  = fake_signature_data_url();
	$fields['website']   = '';
	foreach ( standard_files() as $input => list( $path, $name ) ) {
		$fields[ $input ] = new CURLFile( $path, 'text/plain', $name );
	}
	$ch = curl_init( $form['action'] );
	curl_setopt_array( $ch, array( CURLOPT_POST => true, CURLOPT_POSTFIELDS => $fields, CURLOPT_RETURNTRANSFER => true, CURLOPT_FOLLOWLOCATION => false,
		CURLOPT_CONNECT_TO => array( 'localhost:8080:localhost:80' ), CURLOPT_TIMEOUT => 120 ) );
	curl_multi_add_handle( $multi, $ch );
	$handles[] = $ch;
}
do {
	$status = curl_multi_exec( $multi, $running );
	if ( $running ) {
		curl_multi_select( $multi, 1.0 );
	}
} while ( $running && CURLM_OK === $status );
$burst_ok      = 0;
$burst_limited = 0;
foreach ( $handles as $ch ) {
	$code = curl_getinfo( $ch, CURLINFO_RESPONSE_CODE );
	$body = (string) curl_multi_getcontent( $ch );
	$burst_ok      += 303 === $code ? 1 : 0;
	$burst_limited += false !== strpos( $body, 'Too many attempts' ) ? 1 : 0;
	curl_multi_remove_handle( $multi, $ch );
	curl_close( $ch );
}
curl_multi_close( $multi );
t_ok( $burst_ok <= 5 && $burst_limited >= 3 && $burst_ok + $burst_limited === 8,
	'8 applications sent at the same moment: at most 5 accepted, the rest told "Too many attempts"', "accepted {$burst_ok}, limited {$burst_limited}" );

$blocked  = false;
$accepted = 0;
for ( $i = 0; $i < 6 && ! $blocked; $i++ ) {
	$app = fake_application( array( 'email' => "rate{$i}@example.test", 'email_confirm' => "rate{$i}@example.test" ) );
	$r   = submit( $app, standard_files() );
	if ( 303 === $r['status'] ) {
		++$accepted;
	} elseif ( false !== strpos( $r['body'], 'Too many attempts' ) ) {
		$blocked = true;
	}
}
t_ok( $blocked, 'submissions are blocked after the per-IP limit (5 accepted per hour)' );
t_ok( $accepted <= 5, 'no more than 5 accepted in the window' );

// =============================================================================
t_section( 'Privacy of logs and storage' );
$log = is_file( DEBUG_LOG ) ? file_get_contents( DEBUG_LOG ) : '';
t_ok( false !== strpos( $log, 'event=accepted' ), 'plugin events are logged' );
foreach ( array( 'Testkumari', 'example.test', '98765', '9876543210', '122001', 'Fake Street', '1994-05-17', 'Asha CV' ) as $pii ) {
	t_ok( false === stripos( $log, $pii ), 'debug log contains no applicant data: ' . $pii );
}
$tmp_left = glob( OUTBOX . '/tmp/*' ) ?: array();
t_eq( count( $tmp_left ), 0, 'outbox staging area is empty' );
$web = http( 'GET', 'http://localhost:8080/wp-content/plugins/sqf-application-form/includes/class-sqf-config.php' );
t_ok( '' === trim( $web['body'] ), 'plugin PHP files output nothing when requested directly' );

t_section( 'Delivery admin action' );
$before = glob( '/var/sqf-outbox/submissions/*/meta.json' );
$hashes = array_map( 'md5_file', $before );
foreach ( array( 'deliver_now', 'resend' ) as $task ) {
	$anon = http( 'POST', 'http://localhost:8080/wp-admin/admin-post.php', array( 'action' => 'sqf_delivery', 'task' => $task, 'uuid' => '3f1d2c4b-5a6e-4f70-8a9b-0c1d2e3f4a5b', '_wpnonce' => 'x' ) );
	t_ok( 400 === $anon['status'] && false === stripos( $anon['headers'], 'sqf_result' ), "logged-out {$task} request is rejected (400, nothing run)", 'status ' . $anon['status'] );
}
t_ok( $hashes === array_map( 'md5_file', glob( '/var/sqf-outbox/submissions/*/meta.json' ) ), 'no stored application was touched' );

t_finish();
