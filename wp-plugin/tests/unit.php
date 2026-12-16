<?php
/**
 * Unit and security tests for the plugin's pure-PHP classes. No WordPress
 * needed. Run inside the local container:
 *   docker compose exec -T wordpress php /opt/sqf-tests/unit.php
 */

define( 'ABSPATH', '/var/www/html/' );
require __DIR__ . '/lib.php';

/** Test-only stand-in for WordPress's filter hook: adds one closed post. */
function apply_filters( $tag, $value ) {
	if ( 'sqf_jobs' === $tag ) {
		$value['closed-test'] = array( 'title' => 'Closed test post', 'category' => 'sports', 'bed_ctet' => 'hidden', 'pg_required' => false, 'open' => false );
	}
	return $value;
}
$plugin = getenv( 'SQF_PLUGIN_DIR' ) ?: '/var/www/html/wp-content/plugins/sqf-application-form';
foreach ( array( 'config', 'security', 'rate-limit', 'validator', 'uploads', 'outbox', 'sender' ) as $class ) {
	require $plugin . '/includes/class-sqf-' . $class . '.php';
}

$today = new DateTimeImmutable( '2026-12-01', new DateTimeZone( 'Asia/Kolkata' ) );
function validate( array $post ) {
	global $today;
	return ( new SQF_Validator( $today ) )->validate( $post );
}
function has_error( array $result, $id ) {
	return isset( $result['errors'][ $id ] );
}

// =============================================================================
t_section( 'Validator: valid application' );
$r = validate( fake_application() );
t_eq( $r['errors'], array(), 'complete academic application has no errors' );
t_eq( $r['data']['mobile'], '+919876543210', 'mobile normalised to +91XXXXXXXXXX' );
t_eq( $r['data']['email'], 'asha.test@example.test', 'email domain lower-cased' );
$emp = (array) $r['data']['employment'];
t_eq( $emp['current_ctc_lpa'], 4.5, 'current CTC stored as a number in LPA (spaces trimmed)' );
t_ok( ! isset( $emp['expected_ctc_lpa'] ) && ! isset( $emp['expected_ctc'] ), 'no expected CTC sent (removed 2026-12-09)' );
t_eq( $r['data']['declaration']['typed_name'], 'Asha Testkumari', 'declaration name taken from the full name (typed name removed 2026-12-09)' );
t_eq( $r['data']['father_husband_name'], 'Ravi Testkumar', "father's / husband's name kept when given" );
$r = validate( fake_application( array( 'parent_name' => '' ) ) );
t_ok( ! has_error( $r, 'sqf-parent_name' ) && '' === $r['data']['father_husband_name'], "father's / husband's name optional (2026-12-09)" );
t_ok( has_error( validate( fake_application( array( 'parent_name' => 'R2D2' ) ) ), 'sqf-parent_name' ), "father's / husband's name still checked when given" );
$r = validate( fake_application( array( 'fresher' => '1', 'exp' => array(), 'current_ctc' => '', 'notice_period' => '' ) ) );
t_eq( json_encode( $r['data']['employment'] ), '{}', 'a fresher with no salary sends {} (an object), not []' );
$r = validate( fake_application() );
t_eq( $r['data']['experience'][0]['total_months'], 36, 'experience 2018-06..2021-05 = 36 months' );
t_eq( $r['data']['experience'][1]['total_months'], 67, 'current job counted to submission month (2021-06..2026-12)' );
t_eq( $r['data']['total_experience_months'], 103, 'total experience summed' );
t_eq( $r['data']['declaration']['text'], SQF_Config::DECLARATION_TEXT, 'declaration text taken from server copy' );
t_ok( ! array_key_exists( 'aadhaar', $r['data'] ), 'no Aadhaar key in data' );
$levels = array_column( $r['data']['qualifications'], 'level' );
t_eq( $levels, array( 'class_x', 'class_xii', 'graduation', 'bed', 'ctet' ), 'empty optional PG row dropped; B.Ed./CTET kept for TGT' );

t_section( 'Validator: position' );
t_ok( has_error( validate( fake_application( array( 'job' => '' ) ) ), 'sqf-job' ), 'missing job rejected' );
t_ok( has_error( validate( fake_application( array( 'job' => 'closed-test' ) ) ), 'sqf-job' ), 'closed job rejected' );
t_ok( has_error( validate( fake_application( array( 'job' => '../etc/passwd' ) ) ), 'sqf-job' ), 'unknown job rejected' );

t_section( 'Positions from the live Careers page' );
$open = SQF_Config::open_jobs();
t_eq( count( $open ), 64, '64 posts offered' );
t_eq( array_count_values( array_column( $open, 'category' ) ), array( 'academic' => 18, 'sports' => 36, 'operations' => 3, 'technology' => 7 ), 'posts per category match the page (18 / 36 / 3 / 7)' );
t_ok( ! array_filter( array_column( $open, 'title' ), static function ( $t ) { return false !== stripos( $t, 'SAMPLE' ); } ), 'no SAMPLE posts left' );
t_eq( count( array_unique( array_column( $open, 'title' ) ) ), 64, 'every post title is unique' );
$valid_shape = true;
foreach ( $open as $id => $job ) {
	$valid_shape = $valid_shape && preg_match( '/^[a-z0-9-]+$/', $id ) && isset( SQF_Config::categories()[ $job['category'] ] ) && in_array( $job['bed_ctet'], array( 'hidden', 'optional', 'required' ), true );
}
t_ok( $valid_shape, 'every post has a safe ID, a known category and a B.Ed./CTET rule' );
t_eq( $open['pgt-history']['bed_ctet'] . '/' . $open['lab-assistant']['bed_ctet'] . '/' . $open['coach-boxing']['bed_ctet'], 'required/optional/hidden', 'B.Ed./CTET: required for PGT, optional for Lab Assistant, hidden for sports' );

// Careers page teams (2026-12-16): every post in a team exists, none is in two teams, all 64 are placed.
$team_jobs = array();
foreach ( SQF_Config::teams() as $team ) {
	$team_jobs = array_merge( $team_jobs, $team['jobs'] );
}
t_eq( count( $team_jobs ), count( array_unique( $team_jobs ) ), 'no post is in two careers-page teams' );
t_eq( array_values( array_diff( $team_jobs, array_keys( $open ) ) ), array(), 'every careers-page team post is a real open post' );
t_eq( count( $team_jobs ), 64, 'all 64 posts sit under a careers-page team' );

t_section( 'Per-post age limits' );
// Application date in these tests is 2026-12-01.
$age_case = static function ( $job, $dob ) {
	return validate( fake_application( array( 'job' => $job, 'dob' => $dob ) ) );
};
$r = $age_case( 'assistant-coach-boxing', '1986-12-01' );
t_eq( $r['errors']['sqf-dob'] ?? null, 'This post is open to applicants aged 18 to 39. Check your date of birth or choose another post.', 'Assistant Coach: aged 40 today rejected ("below 40")' );
t_ok( ! has_error( $age_case( 'assistant-coach-boxing', '1986-12-02' ), 'sqf-dob' ), 'Assistant Coach: 39 (40th birthday tomorrow) accepted' );
t_ok( has_error( $age_case( 'coach-boxing', '1981-11-15' ), 'sqf-dob' ), 'Coach: 45 rejected ("below 45")' );
t_ok( ! has_error( $age_case( 'head-coach-boxing', '1967-12-02' ), 'sqf-dob' ), 'Head Coach: 58 accepted ("below 60")' );
t_ok( has_error( $age_case( 'gym-instructor', '1991-06-01' ), 'sqf-dob' ), 'Gym Instructor: 35 rejected ("below 35")' );
t_ok( has_error( $age_case( 'multi-tasking-staff', '2000-11-30' ), 'sqf-dob' ), 'Multi-Tasking Staff: 26 rejected (18–25)' );
t_ok( ! has_error( $age_case( 'multi-tasking-staff', '2001-12-01' ), 'sqf-dob' ), 'Multi-Tasking Staff: 25 accepted' );
$r = $age_case( 'tgt-math', '1957-12-02' );
t_ok( ! has_error( $r, 'sqf-dob' ), 'post without its own limit: 68 accepted (default 18–70)' );
t_eq( $age_case( 'tgt-math', '1955-01-01' )['errors']['sqf-dob'] ?? null, 'You must be between 18 and 70 years old to apply.', 'post without its own limit keeps the general message' );
$app        = fake_application();
$app['job'] = array( 'tgt-math' );
t_ok( has_error( validate( $app ), 'sqf-job' ), 'array instead of string rejected (type juggling)' );

t_section( 'Validator: personal details' );
foreach ( array( 'A', 'Asha123', '<script>alert(1)</script>', "Asha\x00Test", "Asha\nTest" ) as $bad ) {
	t_ok( has_error( validate( fake_application( array( 'full_name' => $bad ) ) ), 'sqf-full_name' ), 'name rejected: ' . json_encode( $bad ) );
}
foreach ( array( "O'Brien-Singh", 'Ánanya D. Rao', 'राम कुमार' ) as $good ) {
	t_ok( ! has_error( validate( fake_application( array( 'full_name' => $good ) ) ), 'sqf-full_name' ), 'name accepted: ' . $good );
}
foreach ( array( '17/05/1994', '17-05-1994', '1994-05-17' ) as $good ) {
	t_ok( ! has_error( validate( fake_application( array( 'dob' => $good ) ) ), 'sqf-dob' ), 'DOB format accepted: ' . $good );
}
foreach ( array( '30/02/1994', '1994-13-01', 'yesterday', '2026-12-01', '2009-01-01', '1950-01-01' ) as $bad ) {
	t_ok( has_error( validate( fake_application( array( 'dob' => $bad ) ) ), 'sqf-dob' ), 'DOB rejected: ' . $bad );
}
t_ok( ! has_error( validate( fake_application( array( 'dob' => '2008-12-01' ) ) ), 'sqf-dob' ), 'exactly 18 today accepted' );
foreach ( array( '9876543210', '09876543210', '+91-98765-43210' ) as $good ) {
	t_ok( ! has_error( validate( fake_application( array( 'mobile' => $good ) ) ), 'sqf-mobile' ), 'mobile accepted: ' . $good );
}
foreach ( array( '5876543210', '987654321', '98765432101', '+1 2025550123', 'abc' ) as $bad ) {
	t_ok( has_error( validate( fake_application( array( 'mobile' => $bad ) ) ), 'sqf-mobile' ), 'mobile rejected: ' . $bad );
}
t_ok( has_error( validate( fake_application( array( 'email' => 'not-an-email' ) ) ), 'sqf-email' ), 'invalid email rejected' );
t_ok( has_error( validate( fake_application( array( 'email_confirm' => 'other@example.test' ) ) ), 'sqf-email_confirm' ), 'email confirmation mismatch rejected' );
t_ok( has_error( validate( fake_application( array( 'email' => 'a<b@example.test', 'email_confirm' => 'a<b@example.test' ) ) ), 'sqf-email' ), 'email with < rejected' );
$e140 = str_repeat( 'a', 64 ) . '@' . str_repeat( 'b', 70 ) . '.test';
t_ok( ! has_error( validate( fake_application( array( 'email' => $e140, 'email_confirm' => $e140 ) ) ), 'sqf-email' ), 'email of 140 characters accepted' );
$e141 = 'a' . $e140;
t_ok( has_error( validate( fake_application( array( 'email' => $e141, 'email_confirm' => $e141 ) ) ), 'sqf-email' ), 'email over 140 characters rejected (dashboard field size)' );

// Shared examples: the dashboard tests check the same list (review 2026-12-04).
$tricky = json_decode( file_get_contents( __DIR__ . '/tricky_inputs.json' ), true );
foreach ( $tricky['emails_accepted'] as $good ) {
	t_ok( ! has_error( validate( fake_application( array( 'email' => $good, 'email_confirm' => $good ) ) ), 'sqf-email' ), 'shared list, email accepted: ' . $good );
}
foreach ( $tricky['emails_refused'] as $bad ) {
	t_ok( has_error( validate( fake_application( array( 'email' => $bad, 'email_confirm' => $bad ) ) ), 'sqf-email' ), 'shared list, email refused on the form: ' . $bad );
}
foreach ( $tricky['multiline_cleaned'] as $case ) {
	$app = fake_application();
	$app['q']['class_xii']['subjects'] = $case['typed'];
	$r   = validate( $app );
	$row = array_values( array_filter( $r['data']['qualifications'] ?? array(), function ( $q ) { return 'Class XII / Diploma' === $q['qualification']; } ) );
	t_eq( $row ? $row[0]['subjects'] : null, $case['sent'], 'shared list, hidden spaces removed: ' . json_encode( $case['typed'] ) );
}

t_section( 'Validator: address' );
t_ok( has_error( validate( fake_application( array( 'pin' => '012345' ) ) ), 'sqf-pin' ), 'PIN starting with 0 rejected' );
t_ok( has_error( validate( fake_application( array( 'pin' => '12345' ) ) ), 'sqf-pin' ), '5-digit PIN rejected' );
t_ok( has_error( validate( fake_application( array( 'state' => 'Atlantis' ) ) ), 'sqf-state' ), 'unknown state rejected' );
t_ok( has_error( validate( fake_application( array( 'addr1' => '' ) ) ), 'sqf-addr1' ), 'missing address line 1 rejected' );
t_ok( has_error( validate( fake_application( array( 'city' => str_repeat( 'a', 101 ) ) ) ), 'sqf-city' ), 'city over 100 characters rejected' );
t_ok( has_error( validate( fake_application( array( 'addr1' => '<img src=x onerror=alert(1)>' ) ) ), 'sqf-addr1' ), 'HTML in address rejected' );

t_section( 'Validator: qualifications' );
t_ok( has_error( validate( fake_application( array( 'q' => array( 'class_xii' => array( 'year' => '2010' ) ) ) ) ), 'sqf-q-class_xii-year' ), 'Class XII year same as Class X rejected' );
t_ok( has_error( validate( fake_application( array( 'q' => array( 'graduation' => array( 'year' => '2011' ) ) ) ) ), 'sqf-q-graduation-year' ), 'Graduation before Class XII rejected' );
t_ok( has_error( validate( fake_application( array( 'q' => array( 'class_x' => array( 'year' => '2006' ) ) ) ) ), 'sqf-q-class_x-year' ), 'Class X less than 13 years after birth rejected' );
t_ok( has_error( validate( fake_application( array( 'q' => array( 'class_x' => array( 'year' => '1949' ) ) ) ) ), 'sqf-q-class_x-year' ), 'year before 1950 rejected' );
t_ok( has_error( validate( fake_application( array( 'q' => array( 'class_x' => array( 'year' => '2028' ) ) ) ) ), 'sqf-q-class_x-year' ), 'year after next year rejected' );
foreach ( array( '78.4%', '100', '8.2/10', 'A1', 'First Division', 'Qualified', 'B+' ) as $good ) {
	t_ok( SQF_Validator::valid_grade( $good ), 'grade accepted: ' . $good );
}
foreach ( array( '101%', '11/10', '78.456', '', '<b>', '%%%', '9/0' ) as $bad ) {
	t_ok( ! SQF_Validator::valid_grade( $bad ), 'grade rejected: ' . json_encode( $bad ) );
}
$app = fake_application();
unset( $app['q']['graduation'] );
t_ok( has_error( validate( $app ), 'sqf-q-graduation-name' ), 'Graduation required for academic post' );
$app['job'] = 'coach-badminton';
t_ok( ! has_error( validate( $app ), 'sqf-q-graduation-name' ), 'Graduation optional for sports post' );
$app = fake_application();
unset( $app['q']['bed'] );
t_ok( has_error( validate( $app ), 'sqf-q-bed-board' ), 'B.Ed. required for TGT' );
$app['job'] = 'yoga-teacher';
t_ok( ! has_error( validate( $app ), 'sqf-q-bed-board' ), 'B.Ed. optional for Yoga Teacher' );
$r      = validate( fake_application( array( 'job' => 'coach-badminton' ) ) );
$levels = array_column( $r['data']['qualifications'], 'level' );
t_ok( ! in_array( 'bed', $levels, true ) && ! in_array( 'ctet', $levels, true ), 'B.Ed./CTET values discarded for a sports post' );
t_ok( has_error( validate( fake_application( array( 'q' => array( 'post_graduation' => array( 'name' => 'M.Sc.' ) ) ) ) ), 'sqf-q-post_graduation-board' ), 'partly filled optional row reports missing fields' );
t_ok( ! has_error( validate( fake_application( array( 'q' => array( 'class_xii' => array( 'subjects' => '' ) ) ) ) ), 'sqf-q-class_xii-subjects' ), 'Class XII stream optional (subjects removed 2026-12-09)' );
$r = validate( fake_application() );
t_eq( $r['data']['qualifications'][1]['subjects'], 'Science (PCM)', 'Class XII stream sent in subjects' );
t_eq( $r['data']['qualifications'][3]['qualification'], 'B.Ed.', 'B.Ed. row has a fixed name' );
t_eq( $r['data']['qualifications'][4]['subjects'], 'Paper II - Mathematics & Science', 'CTET paper sent in subjects' );
t_ok( has_error( validate( fake_application( array( 'q' => array( 'class_xii' => array( 'subjects' => str_repeat( 'a', 141 ) ) ) ) ) ), 'sqf-q-class_xii-subjects' ), 'stream over 140 characters rejected' );
$r = validate( fake_application( array( 'full_name' => '  ', 'dob' => '' ) ) );
t_eq( $r['errors']['sqf-full_name'] ?? null, 'Enter your full name.', 'empty name gets a plain "enter" message (F7)' );
t_eq( $r['errors']['sqf-dob'] ?? null, 'Enter your date of birth.', 'empty date of birth gets a plain "enter" message (F7)' );
$r = validate( fake_application( array( 'full_name' => 'Asha 123' ) ) );
t_ok( false !== strpos( $r['errors']['sqf-full_name'] ?? '', 'using letters' ), 'a wrongly typed name still explains the allowed characters' );
$r = validate( fake_application( array( 'q' => array( 'class_x' => array( 'name' => 'Hacked' ) ) ) ) );
t_eq( $r['data']['qualifications'][0]['qualification'], 'Class X', 'fixed qualification name cannot be changed by client' );
$app       = fake_application();
$app['qa'] = array( 7 => array( 'kind' => 'Diploma', 'name' => 'Extra', 'board' => 'X', 'year' => '2019', 'grade' => 'A' ) );
t_ok( ! empty( validate( $app )['errors'] ), 'additional qualification index beyond 5 rejected' );

t_section( 'Validator: added qualifications (list + degree, 2026-12-09)' );
function added_row( array $row ) {
	$r    = validate( fake_application( array( 'qa' => array( array_merge( array( 'board' => 'Test University', 'year' => '2019', 'grade' => '70%' ), $row ) ) ) ) );
	$rows = array_values( array_filter( $r['data']['qualifications'] ?? array(), static function ( $q ) { return 'additional' === $q['level']; } ) );
	return array( $r, $rows ? $rows[0]['qualification'] : null );
}
list( $r, $name ) = added_row( array( 'kind' => 'Post graduation', 'name' => 'M.Sc. Maths' ) );
t_eq( $name, 'M.Sc. Maths (Post graduation)', 'chosen kind and typed degree are sent together' );
list( $r, $name ) = added_row( array( 'kind' => 'Ph.D.', 'name' => '' ) );
t_eq( $name, 'Ph.D.', 'kind alone is enough' );
list( $r, $name ) = added_row( array( 'kind' => '', 'name' => 'Diploma in Yoga' ) );
t_eq( $name, 'Diploma in Yoga', 'typed degree alone is enough' );
list( $r, $name ) = added_row( array( 'kind' => 'Other', 'name' => 'NTT' ) );
t_eq( $name, 'NTT', '"Other" sends just the typed name' );
list( $r ) = added_row( array( 'kind' => 'Other', 'name' => '' ) );
t_ok( has_error( $r, 'sqf-qa-0-name' ), '"Other" needs a typed name' );
list( $r ) = added_row( array( 'kind' => 'Hacked', 'name' => 'X' ) );
t_ok( has_error( $r, 'sqf-qa-0-kind' ), 'a kind not in the list is rejected' );
list( $r, $name ) = added_row( array( 'kind' => 'Post graduation', 'name' => str_repeat( 'a', 135 ) ) );
t_eq( $name, str_repeat( 'a', 135 ), 'kind dropped when both would pass 140 characters' );

t_section( 'Validator: experience' );
$app            = fake_application();
$app['fresher'] = '1';
t_ok( has_error( validate( $app ), 'sqf-fresher' ), 'fresher with experience rows rejected' );
$app['exp']         = array();
$app['current_ctc'] = '';
$app['notice_period'] = '';
$r = validate( $app );
t_eq( $r['errors'], array(), 'fresher with no rows and no CTC accepted' );
$app['fresher'] = '';
t_ok( has_error( validate( $app ), 'sqf-fresher' ), 'not fresher and no rows rejected' );
$app        = fake_application();
$app['exp'] = array( array( 'designation' => 'A', 'organisation' => 'B', 'from' => '2020-05', 'to' => '2020-04' ) );
t_ok( has_error( validate( $app ), 'sqf-exp-0-to' ), 'end before start rejected' );
$app['exp'][0]['to'] = '2027-01';
t_ok( has_error( validate( $app ), 'sqf-exp-0-to' ), 'future end month rejected' );
$app['exp'][0] = array( 'designation' => 'A', 'organisation' => 'B', 'from' => '2007-01', 'to' => '2008-01' );
t_ok( has_error( validate( $app ), 'sqf-exp-0-from' ), 'start before 14th birthday rejected' );
$app['exp'] = array(
	array( 'designation' => 'A', 'organisation' => 'B', 'from' => '2020-01', 'current' => '1' ),
	array( 'designation' => 'A', 'organisation' => 'B', 'from' => '2021-01', 'current' => '1' ),
);
t_ok( has_error( validate( $app ), 'sqf-exp-0-current' ), 'two current jobs rejected' );
$app['exp'] = array( array( 'designation' => 'A', 'organisation' => 'B', 'from' => '01/2020', 'to' => '12/2020' ) );
$r          = validate( $app );
t_eq( $r['data']['experience'][0]['total_months'] ?? null, 12, 'MM/YYYY accepted; Jan–Dec = 12 months' );
t_eq( $r['data']['experience'][0]['total'] ?? null, '1 year', 'total formatted' );
t_ok( has_error( $r, 'sqf-current_ctc' ) === false && has_error( $r, 'sqf-notice_period' ) === false, 'CTC/notice optional when not currently employed' );
$app = fake_application( array( 'current_ctc' => '', 'notice_period' => '' ) );
$r   = validate( $app );
t_ok( has_error( $r, 'sqf-current_ctc' ) && has_error( $r, 'sqf-notice_period' ), 'CTC and notice period required when currently employed' );
t_ok( has_error( validate( fake_application( array( 'current_ctc' => '4.5 lakh' ) ) ), 'sqf-current_ctc' ), 'non-numeric CTC rejected' );
foreach ( array( '6 LPA', '₹6', '1,200', '6.555', '1000.01', '-3', '6.', 'abc' ) as $bad ) {
	t_ok( has_error( validate( fake_application( array( 'current_ctc' => $bad ) ) ), 'sqf-current_ctc' ), "CTC '{$bad}' rejected (LPA must be a plain number)" );
}
foreach ( array( '0' => 0.0, '.5' => 0.5, '12.75' => 12.75, '1000' => 1000.0 ) as $good => $expect ) {
	$r = validate( fake_application( array( 'current_ctc' => (string) $good ) ) );
	t_eq( ( (array) $r['data']['employment'] )['current_ctc_lpa'] ?? null, $expect, "CTC '{$good}' accepted as {$expect} LPA" );
}
t_ok( has_error( validate( fake_application( array( 'notice_period' => '45 days' ) ) ), 'sqf-notice_period' ), 'notice period outside list rejected' );

t_section( 'Validator: declaration' );
t_ok( has_error( validate( fake_application( array( 'declaration_accept' => '' ) ) ), 'sqf-declaration_accept' ), 'declaration must be accepted' );
t_ok( ! has_error( validate( fake_application( array( 'typed_name' => 'Someone Else' ) ) ), 'sqf-typed_name' ), 'a sent typed name is ignored (field removed 2026-12-09)' );
$r = validate( fake_application( array( 'declaration_text' => 'tampered', 'aadhaar' => '1234 5678 9012' ) ) );
t_eq( $r['data']['declaration']['text'], SQF_Config::DECLARATION_TEXT, 'client cannot replace declaration text' );
t_ok( false === strpos( json_encode( $r['data'] ), '1234 5678 9012' ), 'unknown field (aadhaar) not stored' );

t_section( 'Validator: error messages never echo input' );
$evil = '<script>EVIL</script>';
$r    = validate( fake_application( array( 'full_name' => $evil, 'city' => $evil, 'q' => array( 'class_x' => array( 'grade' => $evil ) ) ) ) );
t_ok( false === strpos( implode( ' ', $r['errors'] ), 'EVIL' ), 'error messages contain no applicant input' );

// =============================================================================
t_section( 'Uploads' );
function upload_set( array $override = array() ) {
	// CV, photo and one proof under each row fake_application() fills in:
	// Class X, Class XII, Graduation, B.Ed., CTET and the two jobs.
	$files = array(
		'doc_cv'          => files_entry( fixture_write( 'cv.pdf', fake_pdf() ), 'My CV.pdf' ),
		'doc_photo'       => files_entry( fixture_write( 'photo.jpg', fake_jpeg() ), 'photo.JPG' ),
		'proof_q_class_x'    => files_entry( fixture_write( 'x.png', fake_png() ), 'class10.png' ),
		'proof_q_class_xii'  => files_entry( fixture_write( 'xii.pdf', fake_pdf() ), 'class12.pdf' ),
		'proof_q_graduation' => files_entry( fixture_write( 'grad.pdf', fake_pdf() ), 'degree.pdf' ),
		'proof_q_bed'        => files_entry( fixture_write( 'bed.pdf', fake_pdf() ), 'bed.pdf' ),
		'proof_q_ctet'       => files_entry( fixture_write( 'ctet.pdf', fake_pdf() ), 'ctet.pdf' ),
		'proof_exp_0'        => files_entry( fixture_write( 'job1.pdf', fake_pdf() ), 'relieving.pdf' ),
		'proof_exp_1'        => files_entry( fixture_write( 'job2.jpg', fake_jpeg() ), 'id-card.jpg' ),
	);
	return array_merge( $files, $override );
}
/** Proof uploads needed for fake_application() with these changes (as the form does). */
function proofs_for( $job_id = 'tgt-math', array $application = array() ) {
	return validate( fake_application( array_merge( array( 'job' => $job_id ), $application ) ) )['proofs'];
}
function check_uploads( array $files, array $post = array(), $job_id = 'tgt-math', $proofs = null ) {
	$jobs      = SQF_Config::jobs();
	$job       = $jobs[ $job_id ];
	$job['id'] = $job_id;
	$post      = array_merge( array( 'sig_data' => fake_signature_data_url() ), $post );
	$u         = new SQF_Uploads( false );
	$GLOBALS['sqf_keep_alive'][] = $u; // Its temp files live as long as the instance.
	return $u->validate( $files, $post, $job, null === $proofs ? proofs_for( $job_id ) : $proofs );
}
$r = check_uploads( upload_set() );
t_eq( $r['errors'], array(), 'CV + photo + 5 qualification proofs + 2 job proofs + drawn signature accepted' );
t_eq( count( $r['files'] ), 10, 'ten files returned (including signature)' );
t_eq( $r['files'][1]['extension'], 'jpg', '.JPG normalised to jpg' );
t_eq( end( $r['files'] )['source'] ?? '', 'drawn', 'signature marked as drawn' );
t_eq(
	array_values( array_filter( array_column( $r['files'], 'slot' ), static function ( $s ) { return 0 === strpos( $s, 'proof_' ); } ) ),
	array( 'proof_class_x', 'proof_class_xii', 'proof_graduation', 'proof_bed', 'proof_ctet', 'proof_experience_1', 'proof_experience_2' ),
	'each proof is sent under its row\'s slot'
);

$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'cv.png', fake_png() ), 'cv.png' ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_cv'] ), 'CV as PNG rejected (CV must be PDF)' );
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'html.pdf', "<html><script>alert(1)</script></html>" ), 'cv.pdf' ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_cv'] ), 'HTML renamed to .pdf rejected (content check)' );
$r = check_uploads( upload_set( array( 'doc_photo' => files_entry( fixture_write( 'pdf.png', fake_pdf() ), 'photo.png' ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_photo'] ), 'PDF renamed to .png rejected' );
foreach ( array( 'shell.php', 'cv.pdf.php', 'cv.phtml', 'cv' ) as $name ) {
	$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'x.pdf', fake_pdf() ), $name ) ) ) );
	t_ok( isset( $r['errors']['sqf-doc_cv'] ), 'dangerous or missing extension rejected: ' . $name );
}
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'big.pdf', fake_pdf_of_size( 5000001 ) ), 'cv.pdf' ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_cv'] ) && false !== strpos( $r['errors']['sqf-doc_cv'], '5 MB' ), '5,000,001-byte file rejected as too large' );
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'max.pdf', fake_pdf_of_size( 5000000 ) ), 'cv.pdf' ) ) ) );
t_ok( ! isset( $r['errors']['sqf-doc_cv'] ), 'exactly 5,000,000-byte file accepted' );
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'empty.pdf', '' ), 'cv.pdf' ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_cv'] ), 'empty file rejected' );
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'enc.pdf', fake_pdf( 0, true ) ), 'cv.pdf' ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_cv'] ) && false !== strpos( $r['errors']['sqf-doc_cv'], 'password' ), 'encrypted PDF rejected' );
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'cut.pdf', truncated_pdf() ), 'cv.pdf' ) ) ) );
t_eq( $r['errors']['sqf-doc_cv'] ?? '', 'The file for CV / résumé is empty or could not be read. Upload it again.', 'incomplete PDF (cut off, no startxref) rejected with the "could not be read" message' );
$cut = fake_pdf() . str_repeat( ' ', 1100 );
$r   = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'tail.pdf', $cut ), 'cv.pdf' ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_cv'] ), 'PDF whose end marker is not in the last 1024 bytes rejected' );
$r = check_uploads( upload_set() );
t_ok( empty( $r['errors'] ), 'complete PDFs (with startxref) accepted' );

// Shared tricky files (tricky_files/, made by make_tricky_files.py): the
// dashboard's tests check the same files and must give the same answers
// (review 2026-12-04: the form used to accept some files the dashboard refuses).
foreach ( json_decode( file_get_contents( __DIR__ . '/tricky_files/files.json' ), true ) as $case ) {
	$slot   = 'application/pdf' === $case['mime'] ? 'doc_cv' : 'doc_photo';
	$ext    = pathinfo( $case['name'], PATHINFO_EXTENSION );
	$r      = check_uploads( upload_set( array( $slot => files_entry( fixture_write( 'tricky.' . $ext, file_get_contents( __DIR__ . '/tricky_files/' . $case['name'] ) ), 'file.' . $ext ) ) ) );
	$error  = $r['errors'][ 'sqf-' . $slot ] ?? '';
	t_eq( '' === $error, $case['accepted'], 'shared file ' . ( $case['accepted'] ? 'accepted' : 'refused on the form' ) . ': ' . $case['name'], $error );
}
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'xfa.pdf', file_get_contents( __DIR__ . '/tricky_files/fillable-xfa-form.pdf' ) ), 'cv.pdf' ) ) ) );
t_eq( $r['errors']['sqf-doc_cv'] ?? '', 'The file for CV / résumé has fillable or interactive parts. Print it to PDF (or save it as a plain PDF) and upload that.', 'fillable PDF: the applicant is told how to fix it' );
$r = check_uploads( upload_set( array( 'doc_photo' => files_entry( fixture_write( 'cut.jpg', file_get_contents( __DIR__ . '/tricky_files/cut-off-photo.jpg' ) ), 'photo.jpg' ) ) ) );
t_eq( $r['errors']['sqf-doc_photo'] ?? '', 'The file for Recent photograph is damaged or incomplete. Upload it again, or take a new photo or scan.', 'cut-off photo: the applicant is told to upload it again' );
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( '/nonexistent', 'cv.pdf', UPLOAD_ERR_INI_SIZE ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_cv'] ), 'PHP upload_max_filesize error reported as too large' );
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( '/nonexistent', 'cv.pdf', UPLOAD_ERR_NO_FILE ) ) ) );
t_ok( isset( $r['errors']['sqf-doc_cv'] ), 'missing required CV rejected' );
$files = upload_set();
unset( $files['doc_photo'] );
t_ok( isset( check_uploads( $files )['errors']['sqf-doc_photo'] ), 'missing required photo rejected' );
$arr = upload_set( array( 'doc_cv' => array( 'name' => array( 'a.pdf' ), 'tmp_name' => array( '/x' ), 'error' => array( 0 ), 'size' => array( 1 ) ) ) );
t_ok( isset( check_uploads( $arr )['errors']['sqf-doc_cv'] ), 'array-style upload for a single input ignored (treated as missing)' );
$r = check_uploads( upload_set( array( 'doc_cv' => files_entry( fixture_write( 'cv2.pdf', fake_pdf() ), '../../../etc/evil.pdf' ) ) ) );
t_eq( $r['files'][0]['original_name'] ?? null, 'evil.pdf', 'path components stripped from original filename' );
foreach ( array( 'doc_marksheet_1', 'doc_degree_1', 'doc_bedctet_1', 'doc_experience_1' ) as $old ) {
	$r = check_uploads( upload_set( array( $old => files_entry( fixture_write( "old-{$old}.pdf", fake_pdf() ), 'old.pdf' ) ) ) );
	t_ok( ! in_array( substr( $old, 0, -2 ), array_column( $r['files'], 'slot' ), true ), "removed upload {$old} is ignored if sent" );
}

t_section( 'Uploads: proof under each qualification and job (2026-12-03)' );
$files = upload_set();
unset( $files['proof_q_class_x'] );
$r = check_uploads( $files );
t_eq( $r['errors']['sqf-proof_q_class_x'] ?? '', 'Upload the mark sheet or certificate for Class X.', 'Class X without its mark sheet: error under Class X' );
$files = upload_set();
unset( $files['proof_exp_1'] );
$r = check_uploads( $files );
t_ok( 0 === strpos( $r['errors']['sqf-proof_exp_1'] ?? '', 'Upload a proof for job 2, for example an experience letter' ), 'job 2 without its proof: error under job 2' );
$r = check_uploads( upload_set( array( 'proof_exp_0' => files_entry( fixture_write( 'job.gif', "GIF89a\x01\x00\x01\x00" ), 'job.gif' ) ) ) );
t_ok( isset( $r['errors']['sqf-proof_exp_0'] ), 'proof that is not PDF, JPG or PNG rejected' );
$r = check_uploads( upload_set( array( 'proof_exp_0' => files_entry( fixture_write( 'jobbig.pdf', fake_pdf_of_size( 5000001 ) ), 'job.pdf' ) ) ) );
t_ok( false !== strpos( $r['errors']['sqf-proof_exp_0'] ?? '', '5 MB' ), 'proof over 5 MB rejected' );
$r = check_uploads( upload_set( array( 'proof_q_post_graduation' => files_entry( fixture_write( 'pg.pdf', fake_pdf() ), 'pg.pdf' ) ) ) );
t_ok( empty( $r['errors'] ) && ! in_array( 'proof_post_graduation', array_column( $r['files'], 'slot' ), true ), 'file under an empty qualification (Post graduation) is ignored, not sent' );
$r = check_uploads( upload_set( array( 'proof_exp_5' => files_entry( fixture_write( 'job6.pdf', fake_pdf() ), 'job6.pdf' ) ) ) );
t_eq( count( $r['files'] ), 10, 'file under an empty job box is ignored, not sent' );
// Sports post: B.Ed. and CTET rows are hidden and discarded, so are their proofs.
$sports = upload_set();
$r      = check_uploads( $sports, array(), 'coach-badminton' );
t_ok( empty( $r['errors'] ), 'sports post: proofs accepted' );
t_ok( ! array_intersect( array( 'proof_bed', 'proof_ctet' ), array_column( $r['files'], 'slot' ) ), 'sports post: B.Ed./CTET proofs ignored (rows not sent)' );
// Additional qualification: proof required once it is filled in.
$extra  = array( 'qa' => array( array( 'kind' => 'Diploma', 'name' => 'Diploma in Yoga', 'board' => 'Test Institute', 'year' => '2019', 'grade' => '75%' ) ) );
$proofs = proofs_for( 'tgt-math', $extra );
$r      = check_uploads( upload_set(), array(), 'tgt-math', $proofs );
t_eq( $r['errors']['sqf-proof_qa_0'] ?? '', 'Upload the mark sheet or certificate for added qualification 1.', 'additional qualification without its certificate: error' );
$r = check_uploads( upload_set( array( 'proof_qa_0' => files_entry( fixture_write( 'qa.pdf', fake_pdf() ), 'qa.pdf' ) ) ), array(), 'tgt-math', $proofs );
t_ok( in_array( 'proof_additional_1', array_column( $r['files'], 'slot' ), true ), 'additional qualification certificate sent as proof_additional_1' );
// Fresher: no job proofs.
$fresher = proofs_for( 'tgt-math', array( 'fresher' => '1', 'exp' => array( array( 'designation' => '', 'organisation' => '', 'from' => '', 'to' => '', 'current' => '' ), array( 'designation' => '', 'organisation' => '', 'from' => '', 'to' => '', 'current' => '' ) ), 'current_ctc' => '', 'notice_period' => '' ) );
t_eq( array_filter( array_column( $fresher, 'job' ) ), array(), 'fresher: no job proof asked for' );
$files = upload_set();
unset( $files['proof_exp_0'], $files['proof_exp_1'] );
t_ok( empty( check_uploads( $files, array(), 'tgt-math', $fresher )['errors'] ), 'fresher: accepted without job proofs' );
// Jobs are numbered in the order sent: a job in box 4 alone is job 1 to the dashboard.
$gap = proofs_for( 'tgt-math', array( 'exp' => array( 1 => array( 'designation' => '', 'organisation' => '', 'from' => '', 'to' => '', 'current' => '' ), 3 => array( 'designation' => 'Coach', 'organisation' => 'Gap School', 'from' => '2022-01', 'to' => '2023-01' ) ) ) );
t_eq( array_column( array_values( array_filter( $gap, static function ( $p ) { return $p['job']; } ) ), 'slot', 'input' ), array( 'proof_exp_0' => 'proof_experience_1', 'proof_exp_3' => 'proof_experience_2' ), 'job proofs numbered in the order the jobs are sent' );

t_section( 'Uploads: totals' );
// Nine 4.6 MB files (CV + 8 proofs, one for an additional qualification) = 41.4 MB.
$big = upload_set( array( 'proof_qa_0' => files_entry( fixture_write( 'bigqa.pdf', fake_pdf_of_size( 4600000 ) ), 'qa.pdf' ) ) );
foreach ( array( 'doc_cv', 'proof_q_class_x', 'proof_q_class_xii', 'proof_q_graduation', 'proof_q_bed', 'proof_q_ctet', 'proof_exp_0', 'proof_exp_1', 'doc_photo' ) as $i => $input ) {
	$name          = 'doc_photo' === $input ? "big{$i}.jpg" : "big{$i}.pdf";
	$content       = 'doc_photo' === $input ? fake_jpeg() : fake_pdf_of_size( 4600000 );
	$big[ $input ] = files_entry( fixture_write( $name, $content ), $name );
}
t_ok( isset( check_uploads( $big, array(), 'tgt-math', $proofs )['errors']['sqf-documents'] ), 'over 40,000,000 bytes in total rejected' );
t_eq( SQF_Uploads::total_message(), 'Your files are too large in total. Upload files totalling no more than 40 MB.', 'total limit message says 40 MB' );
$most = upload_set();
foreach ( array( 'doc_cv', 'proof_q_class_x', 'proof_q_class_xii', 'proof_q_graduation', 'proof_q_bed', 'proof_q_ctet', 'proof_exp_0', 'proof_exp_1' ) as $i => $input ) {
	$most[ $input ] = files_entry( fixture_write( "most{$i}.pdf", fake_pdf_of_size( 4900000 ) ), "most{$i}.pdf" );
}
t_ok( ! isset( check_uploads( $most )['errors']['sqf-documents'] ), 'just under 40 MB in total accepted (was over the old 20 MB limit)' );

t_section( 'Uploads: signature' );
t_ok( isset( check_uploads( upload_set(), array( 'sig_data' => fake_signature_data_url( false ) ) )['errors']['sqf-signature'] ), 'blank drawn signature rejected' );
t_ok( isset( check_uploads( upload_set(), array( 'sig_data' => 'data:image/svg+xml;base64,PHN2Zz4=' ) )['errors']['sqf-signature'] ), 'SVG data URL rejected' );
t_ok( isset( check_uploads( upload_set(), array( 'sig_data' => 'data:image/png;base64,' . base64_encode( '<html>' ) ) )['errors']['sqf-signature'] ), 'non-PNG bytes in PNG data URL rejected' );
t_ok( isset( check_uploads( upload_set(), array( 'sig_data' => 'data:image/png;base64,' . str_repeat( 'A', 1000001 ) ) )['errors']['sqf-signature'] ), 'oversized data URL rejected' );
t_ok( isset( check_uploads( upload_set(), array( 'sig_data' => '' ) )['errors']['sqf-signature'] ), 'missing signature rejected' );
$r = check_uploads( upload_set( array( 'sig_file' => files_entry( fixture_write( 'sig.png', fake_png() ), 'sig.png' ) ) ), array( 'sig_data' => '' ) );
t_ok( ! isset( $r['errors']['sqf-signature'] ), 'uploaded signature image accepted' );
$r = check_uploads( upload_set( array( 'sig_file' => files_entry( fixture_write( 'sigw.png', fake_png( false ) ), 'sig.png' ) ) ), array( 'sig_data' => '' ) );
t_ok( isset( $r['errors']['sqf-signature'] ), 'blank uploaded signature rejected' );
$r = check_uploads( upload_set( array( 'sig_file' => files_entry( fixture_write( 'sig.pdf', fake_pdf() ), 'sig.pdf' ) ) ), array( 'sig_data' => '' ) );
t_ok( isset( $r['errors']['sqf-signature'] ), 'PDF signature rejected' );

// =============================================================================
t_section( 'Security: tokens, references, IP, logging' );
$key   = 'test-key-' . bin2hex( random_bytes( 8 ) );
$now   = 1764547200;
$token = SQF_Security::issue_token( $key, $now );
$ok    = SQF_Security::verify_token( $token, $key, $now + 60, 86400 );
t_ok( $ok['ok'] && SQF_Security::is_uuid4( $ok['uuid'] ), 'issued token verifies and carries a v4 UUID' );
t_eq( SQF_Security::verify_token( $token, 'other-key', $now, 86400 )['reason'] ?? '', 'invalid', 'token with another key rejected' );
$tampered = preg_replace( '/^[0-9a-f]/', 'f' === $token[0] ? 'e' : 'f', $token );
t_eq( SQF_Security::verify_token( $tampered, $key, $now, 86400 )['reason'] ?? '', 'invalid', 'token with changed UUID rejected' );
t_eq( SQF_Security::verify_token( $token, $key, $now + 86401, 86400 )['reason'] ?? '', 'expired', 'token older than 24 hours rejected' );
t_eq( SQF_Security::verify_token( SQF_Security::issue_token( $key, $now + 3600 ), $key, $now, 86400 )['reason'] ?? '', 'expired', 'token from the future rejected' );
t_eq( SQF_Security::verify_token( array( $token ), $key, $now, 86400 )['ok'], false, 'array token rejected' );
$refs = array();
for ( $i = 0; $i < 500; $i++ ) {
	$refs[] = SQF_Security::reference( $today );
}
t_ok( count( array_filter( $refs, array( 'SQF_Security', 'is_reference' ) ) ) === 500, 'references match SQF-YYMMDD-XXXXXX with Crockford alphabet' );
t_ok( 0 === strpos( $refs[0], 'SQF-261201-' ), 'reference date is the IST submission date' );
t_ok( count( array_unique( $refs ) ) === 500, '500 references are all different' );
t_ok( ! preg_match( '/[ILOU]/', implode( '', array_map( function ( $r ) { return substr( $r, 11 ); }, $refs ) ) ), 'no I, L, O or U in references' );
t_eq( SQF_Security::client_ip( array( 'REMOTE_ADDR' => '203.0.113.9', 'HTTP_X_FORWARDED_FOR' => '1.2.3.4' ) ), '203.0.113.9', 'X-Forwarded-For ignored without a trusted proxy' );
t_eq( SQF_Security::client_ip( array( 'REMOTE_ADDR' => '10.0.0.2', 'HTTP_X_FORWARDED_FOR' => '1.2.3.4, 198.51.100.7' ), array( '10.0.0.2' ) ), '198.51.100.7', 'trusted proxy: right-most untrusted hop used' );
t_eq( SQF_Security::client_ip( array( 'REMOTE_ADDR' => 'not-an-ip' ) ), null, 'invalid REMOTE_ADDR rejected' );
$log = tempnam( sys_get_temp_dir(), 'sqflog' );
ini_set( 'error_log', $log );
SQF_Security::log( 'accepted', array( 'uuid' => 'abc', 'email' => 'asha.test@example.test', 'reference' => "SQF-1\nINJECT" ) );
$line = file_get_contents( $log );
t_ok( false === strpos( $line, 'example.test' ), 'log drops non-whitelisted keys (email)' );
t_ok( 1 === substr_count( trim( $line ), "\n" ) + 1 && false !== strpos( $line, 'SQF-1INJECT' ), 'log values cannot inject new lines' );
unlink( $log );
ini_restore( 'error_log' );

// =============================================================================
t_section( 'Outbox' );
$base   = sys_get_temp_dir() . '/sqf-outbox-test-' . bin2hex( random_bytes( 4 ) );
$web    = sys_get_temp_dir() . '/sqf-web-test-' . bin2hex( random_bytes( 4 ) );
mkdir( $base, 0700 );
mkdir( $web, 0755 );
mkdir( $web . '/inside', 0700 );
$copy = function ( $from, $to ) {
	return copy( $from, $to );
};
$utc       = new DateTimeImmutable( '2026-12-01T09:00:00Z' );
$validated = validate( fake_application() );
$record    = $validated['data'];
$files     = check_uploads( upload_set() )['files'];

foreach ( array( '' => 'outbox_not_configured', 'relative/path' => 'outbox_not_configured', '/nonexistent/x' => 'outbox_unavailable', $web . '/inside' => 'outbox_inside_web_root' ) as $dir => $expected ) {
	try {
		new SQF_Outbox( $dir, array( $web ) );
		t_ok( false, 'outbox rejected: ' . $expected );
	} catch ( SQF_Outbox_Exception $e ) {
		t_eq( $e->getMessage(), $expected, 'outbox rejected: ' . $expected );
	}
}

$outbox = new SQF_Outbox( $base, array( $web ) );
$uuid   = SQF_Security::uuid4();
$res    = $outbox->store( $uuid, 'fp-1', $record, $files, $copy, $utc );
t_eq( $res['status'], 'stored', 'submission stored' );
$dir = $base . '/submissions/' . $uuid;
t_ok( SQF_Security::is_reference( $res['meta']['reference'] ), 'reference generated' );
t_eq( substr( sprintf( '%o', fileperms( $dir ) ), -4 ), '0700', 'submission directory is 0700' );
t_eq( substr( sprintf( '%o', fileperms( $dir . '/submission.json' ) ), -4 ), '0600', 'submission.json is 0600' );
$json = json_decode( file_get_contents( $dir . '/submission.json' ), true );
t_eq( $json['reference'], $res['meta']['reference'], 'record contains the reference' );
t_eq( $json['submitted_at'], '2026-12-01T09:00:00Z', 'submitted time stored in UTC' );
t_eq( count( $json['files'] ), 10, 'ten files recorded (CV, photo, 7 proofs, signature)' );
$ok_names = true;
foreach ( $json['files'] as $f ) {
	$path = $dir . '/files/' . $f['stored_name'];
	$ok_names = $ok_names && preg_match( '/^[0-9a-f]{32}\.(pdf|jpg|png)$/', $f['stored_name'] ) && hash_file( 'sha256', $path ) === $f['sha256'] && '0600' === substr( sprintf( '%o', fileperms( $path ) ), -4 );
}
t_ok( $ok_names, 'files stored under random names, 0600, with matching SHA-256' );
t_ok( false === stripos( file_get_contents( $dir . '/submission.json' ), 'aadhaar' ), 'no Aadhaar in stored record' );
t_eq( count( glob( $base . '/tmp/*' ) ), 0, 'staging area empty after store' );

$again = $outbox->store( $uuid, 'fp-1', $record, $files, $copy, $utc );
t_ok( 'duplicate' === $again['status'] && $again['meta']['reference'] === $res['meta']['reference'], 'same UUID and applicant returns the original reference' );
t_eq( $outbox->store( $uuid, 'fp-OTHER', $record, $files, $copy, $utc )['status'], 'uuid_conflict', 'same UUID, different applicant reported as conflict' );
t_eq( count( glob( $base . '/submissions/*' ) ), 1, 'no extra submission created by duplicates' );

$fail_uuid = SQF_Security::uuid4();
$refs_before = count( glob( $base . '/refs/*' ) );
try {
	$outbox->store( $fail_uuid, 'fp-2', $record, $files, function () { return false; }, $utc );
	t_ok( false, 'failed file move raises an error' );
} catch ( SQF_Outbox_Exception $e ) {
	t_eq( $e->getMessage(), 'file_move_failed', 'failed file move raises an error' );
}
t_ok( ! is_dir( $base . '/submissions/' . $fail_uuid ) && 0 === count( glob( $base . '/tmp/*' ) ), 'failed store leaves no partial submission' );
t_eq( count( glob( $base . '/refs/*' ) ), $refs_before, 'failed store releases its reference' );
try {
	$outbox->store( '../../etc', 'fp', $record, $files, $copy, $utc );
	t_ok( false, 'path-like UUID rejected' );
} catch ( SQF_Outbox_Exception $e ) {
	t_eq( $e->getMessage(), 'invalid_uuid', 'path-like UUID rejected' );
}


// =============================================================================
t_section( 'Sender: settings' );
$secret = str_repeat( 'k', 40 ); // Fake test secret.
t_eq( SQF_Sender::config_error( '', $secret ), 'url_missing', 'no dashboard URL: not configured' );
t_eq( SQF_Sender::config_error( 'http://dashboard.example.test/x', $secret ), 'url_not_https', 'plain http refused' );
t_eq( SQF_Sender::config_error( 'http://frappe:8080/x', $secret, true ), null, 'plain http allowed only when explicitly enabled (local stack)' );
t_eq( SQF_Sender::config_error( 'https://user:pw@dashboard.example.test/x', $secret ), 'url_invalid', 'credentials in the URL refused' );
t_eq( SQF_Sender::config_error( 'https://dashboard.example.test/x', '' ), 'secret_missing', 'missing secret refused' );
t_eq( SQF_Sender::config_error( 'https://dashboard.example.test/x', str_repeat( 'k', 31 ) ), 'secret_too_short', 'secret under 32 bytes refused' );
t_eq( SQF_Sender::config_error( 'https://dashboard.example.test/x', $secret ), null, 'https URL and 32+ byte secret accepted' );

t_section( 'Sender: retry timing (bounded exponential backoff)' );
$delays = array();
foreach ( array( 1, 2, 3, 9, 15, 40 ) as $n ) {
	$delays[ $n ] = array( SQF_Sender::retry_delay( $n, 0.0 ), SQF_Sender::retry_delay( $n, 0.999999 ) );
}
t_ok( $delays[1][0] >= 60 && $delays[1][1] <= 72, 'first retry after about 1 minute (60-72 s)', var_export( $delays[1], true ) );
t_ok( $delays[2][0] >= 96 && $delays[3][0] >= 192, 'delay doubles each attempt' );
t_ok( $delays[9][1] <= 21600 * 1.2 && $delays[40][1] <= 21600 * 1.2 && $delays[40][0] >= 21600 * 0.8, 'delay is capped at about 6 hours' );
$total = 0;
for ( $n = 1; $n < SQF_Sender::MAX_ATTEMPTS; $n++ ) {
	$total += SQF_Sender::retry_delay( $n, 0.0 );
}
t_ok( $total > 24 * 3600 && SQF_Sender::MAX_ATTEMPTS <= 20, 'retries stop after a bounded number of attempts spanning more than a day', 'minimum total ' . round( $total / 3600, 1 ) . ' h' );

t_section( 'Sender: delivery' );
$sbase = sys_get_temp_dir() . '/sqf-sender-test-' . bin2hex( random_bytes( 4 ) );
mkdir( $sbase, 0700 );
$sout = new SQF_Outbox( $sbase, array( $web ) );
$slog = sys_get_temp_dir() . '/sqf-sender-log-' . bin2hex( random_bytes( 4 ) );
ini_set( 'error_log', $slog );

/** Fake dashboard: records each request and answers from a script. */
$calls   = array();
$answers = array();
$transport = function ( $url, array $args ) use ( &$calls, &$answers ) {
	$calls[] = array( 'url' => $url, 'args' => $args );
	$answer  = array_shift( $answers );
	return is_callable( $answer ) ? $answer( $args ) : $answer;
};
$ok_reply = function ( $uuid, $reference, $status = 'created' ) {
	return array( 'code' => 200, 'body' => json_encode( array( 'message' => array( 'submission_uuid' => $uuid, 'reference' => $reference, 'status' => $status ) ) ) );
};
$clock  = null; // The fake clock reads $now unless a test sets $clock.
$sender = new SQF_Sender( $sout, 'https://dashboard.example.test/api/method/recruitment_dashboard.api.ingest', $secret, $transport, function () { return 0.5; }, function () use ( &$now, &$clock ) { return null === $clock ? $now : ( is_array( $clock ) ? array_shift( $clock ) : $clock ); } );
$new = function () use ( $sout, $record, $files, $copy, $utc ) {
	$uuid = SQF_Security::uuid4();
	$res  = $sout->store( $uuid, 'fp-' . $uuid, $record, $files, $copy, $utc );
	return array( $uuid, $res['meta']['reference'] );
};
$now = 1800000000;

// A successful delivery.
list( $uuid, $ref ) = $new();
$stored_json = file_get_contents( $sbase . '/submissions/' . $uuid . '/submission.json' );
$stored_bytes = array();
foreach ( json_decode( $stored_json, true )['files'] as $f ) {
	$stored_bytes[ $f['stored_name'] ] = file_get_contents( $sbase . '/submissions/' . $uuid . '/files/' . $f['stored_name'] );
}
$answers     = array( $ok_reply( $uuid, $ref ) );
t_eq( $sender->deliver( $uuid, $now ), 'delivered', 'confirmed delivery reported as delivered' );
$req = $calls[0]['args'];
t_eq( $calls[0]['url'], 'https://dashboard.example.test/api/method/recruitment_dashboard.api.ingest', 'sent to the configured URL' );
t_eq( $req['headers']['X-Recruitment-Timestamp'], (string) $now, 'timestamp header is the send time' );
t_ok( hash_equals( hash_hmac( 'sha256', $now . '.' . $req['body'], $secret ), $req['headers']['X-Recruitment-Signature'] ), 'signature is HMAC-SHA256 of "timestamp.body"' );
t_ok( preg_match( '/^multipart\/form-data; boundary=(----sqf[0-9a-f]{32})$/', $req['headers']['Content-Type'], $bm ) === 1, 'multipart content type with a random boundary' );
$parts = array_slice( explode( '--' . $bm[1], $req['body'] ), 1, -1 );
t_eq( count( $parts ), 1 + count( $files ), 'one payload part plus one part per file' );
t_ok( false !== strpos( $parts[0], "name=\"payload\"\r\nContent-Type: application/json\r\n\r\n" . $stored_json . "\r\n" ), 'payload part is submission.json byte for byte' );
$manifest = json_decode( $stored_json, true )['files'];
$parts_ok = true;
foreach ( $manifest as $i => $f ) {
	$content  = $stored_bytes[ $f['stored_name'] ];
	$parts_ok = $parts_ok && false !== strpos( $parts[ $i + 1 ], 'name="' . $f['slot'] . '"; filename="' . $f['stored_name'] . "\"\r\nContent-Type: " . $f['mime'] . "\r\n\r\n" . $content . "\r\n" );
}
t_ok( $parts_ok, 'file parts are named by slot, with the stored name and exact bytes' );
t_ok( ! is_dir( $sbase . '/submissions/' . $uuid ), 'local copy and files deleted after confirmation' );
t_ok( is_file( $sbase . '/refs/' . $ref ), 'reference reservation kept (never reissued)' );

// A "duplicate" confirmation also counts as delivered (an earlier try got through).
list( $uuid, $ref ) = $new();
$answers = array( $ok_reply( $uuid, $ref, 'duplicate' ) );
t_eq( $sender->deliver( $uuid, $now ), 'delivered', 'dashboard "duplicate" reply also confirms delivery' );

// Replies that do not confirm this application keep the local copy.
foreach ( array(
	'reply names another reference'  => function ( $u, $r ) use ( $ok_reply ) { return $ok_reply( $u, 'SQF-261201-ZZZZZZ' ); },
	'reply names another UUID'       => function ( $u, $r ) use ( $ok_reply ) { return $ok_reply( SQF_Security::uuid4(), $r ); },
	'reply is not JSON'              => function () { return array( 'code' => 200, 'body' => '<html>OK</html>' ); },
	'reply has an unknown status'    => function ( $u, $r ) use ( $ok_reply ) { return $ok_reply( $u, $r, 'queued' ); },
) as $label => $make ) {
	list( $uuid, $ref ) = $new();
	$answers = array( $make( $uuid, $ref ) );
	$result  = $sender->deliver( $uuid, $now );
	$meta    = $sout->find( $uuid );
	t_ok( 'retry' === $result && null !== $sout->submission_dir( $uuid ) && 'reply_mismatch' === $meta['last_error'], $label . ': kept for retry', $result );
	$sout->remove_submission( $uuid ); // Keep later delivery runs independent.
}

// Dashboard down: retried later with backoff, nothing lost, no duplicate sends.
list( $uuid, $ref ) = $new();
$calls   = array();
$answers = array( array( 'code' => 503, 'body' => '' ) );
t_eq( $sender->deliver( $uuid, $now ), 'retry', 'HTTP 503: will retry' );
$meta = $sout->find( $uuid );
t_ok( 'pending' === $meta['status'] && 1 === $meta['attempts'] && 'http_503' === $meta['last_error'], 'attempt and error code recorded in meta.json' );
t_eq( $meta['next_attempt_at'], $now + SQF_Sender::retry_delay( 1, 0.5 ), 'next attempt scheduled with backoff' );
t_eq( $sender->deliver( $uuid, $now + 10 ), 'not_due', 'not sent again before it is due' );
t_eq( $sender->deliver_due( $now + 10 ), array(), 'delivery run skips submissions that are not due' );
$answers = array( array( 'error' => 'http_request_failed' ) );
t_eq( $sender->deliver_due( $meta['next_attempt_at'] ), array( 'retry' => 1 ), 'network error: will retry' );
$meta = $sout->find( $uuid );
t_ok( 2 === $meta['attempts'] && 'transport_http_request_failed' === $meta['last_error'], 'second attempt recorded' );
$answers = array( array( 'code' => 429, 'body' => '' ) );
$sender->deliver_due( $meta['next_attempt_at'] );
$meta    = $sout->find( $uuid );
$answers = array( $ok_reply( $uuid, $ref ) );
t_eq( $sender->deliver_due( $meta['next_attempt_at'] ), array( 'delivered' => 1 ), 'delivered once the dashboard is back' );
t_eq( count( $calls ), 4, 'exactly one request per attempt' );
$same = true;
foreach ( $calls as $call ) {
	$same = $same && false !== strpos( $call['args']['body'], '"submission_uuid": "' . $uuid . '"' ) && false !== strpos( $call['args']['body'], '"reference": "' . $ref . '"' );
}
t_ok( $same, 'every retry resends the same UUID and reference (the dashboard deduplicates)' );

// 401 (for example a secret mismatch) is retried; refusals are not.
list( $uuid, $ref ) = $new();
$answers = array( array( 'code' => 401, 'body' => '' ) );
t_eq( $sender->deliver( $uuid, $now ), 'retry', 'HTTP 401: will retry (fixable configuration)' );
$pending_401 = $uuid;
foreach ( array( 400, 409, 413, 415, 422 ) as $code ) {
	list( $uuid, $ref ) = $new();
	$answers = array( array( 'code' => $code, 'body' => '{"exc_type": "IngestHTTPError"}' ) );
	$result  = $sender->deliver( $uuid, $now );
	$meta    = $sout->find( $uuid );
	t_ok( 'failed' === $result && 'failed' === $meta['status'] && "http_{$code}" === $meta['last_error'] && null !== $sout->submission_dir( $uuid ), "HTTP {$code}: marked failed, kept for a manual resend" );
}
// Someone is told when an application fails for good (review 2026-12-04).
$alerts = array();
$sender->on_failed( function ( $reference, $reason ) use ( &$alerts ) { $alerts[] = array( $reference, $reason ); } );
list( $a_uuid, $a_ref ) = $new();
$answers = array( array( 'code' => 415, 'body' => '' ) );
$sender->deliver( $a_uuid, $now );
t_eq( $alerts, array( array( $a_ref, 'http_415' ) ), 'a refused application raises one alert, with reference and reason code only' );
$alerts  = array();
list( $uuid2, $ref2 ) = $new();
$answers = array( array( 'code' => 503, 'body' => '' ) );
$sender->deliver( $uuid2, $now );
t_eq( $alerts, array(), 'no alert for a failure that will be retried' );
$sout->remove_submission( $a_uuid );
$sout->remove_submission( $uuid2 );
$sender = new SQF_Sender( $sout, 'https://dashboard.example.test/api/method/recruitment_dashboard.api.ingest', $secret, $transport, function () { return 0.5; }, function () use ( &$now, &$clock ) { return null === $clock ? $now : ( is_array( $clock ) ? array_shift( $clock ) : $clock ); } );

$calls   = array();
$answers = array( array( 'code' => 503, 'body' => '' ) );
t_eq( $sender->deliver_due( $now + 86400 * 29 ), array( 'retry' => 1 ), 'delivery runs skip failed submissions (only the pending one is retried)' );
t_ok( 1 === count( $calls ) && false !== strpos( $calls[0]['args']['body'], $pending_401 ), 'the one request was for the pending submission' );

// Manual resend of a failed one.
$answers = array( $ok_reply( $uuid, $ref ) );
t_eq( $sender->resend( $uuid, $now ), 'delivered', 'manual resend delivers a failed submission' );
t_ok( null === $sout->submission_dir( $uuid ), 'resent submission removed after confirmation' );

// Bounded: give up after MAX_ATTEMPTS.
list( $uuid, $ref ) = $new();
$meta = $sout->find( $uuid );
$meta['attempts'] = SQF_Sender::MAX_ATTEMPTS - 1;
$sout->update_meta( $uuid, $meta );
$answers = array( array( 'code' => 503, 'body' => '' ) );
t_eq( $sender->deliver( $uuid, $now ), 'failed', 'stops retrying after ' . SQF_Sender::MAX_ATTEMPTS . ' attempts' );
t_eq( $sout->find( $uuid )['last_error'], 'http_503_gave_up', 'gave-up reason recorded' );
t_ok( null !== $sout->submission_dir( $uuid ), 'and the application is still kept' );

// Refused signatures (401) never count towards giving up (review 2026-12-04).
list( $uuid, $ref ) = $new();
$meta = $sout->find( $uuid );
$meta['attempts'] = SQF_Sender::MAX_ATTEMPTS + 3;
$meta['auth_failures'] = 4;
$sout->update_meta( $uuid, $meta );
$answers = array( array( 'code' => 401, 'body' => '' ) );
t_eq( $sender->deliver( $uuid, $now ), 'retry', 'HTTP 401 after many attempts: still retried, not given up' );
t_eq( $sout->find( $uuid )['auth_failures'], 5, '401 answers are counted separately' );
$answers = array( array( 'code' => 503, 'body' => '' ) );
$meta = $sout->find( $uuid );
$meta['next_attempt_at'] = $now;
$sout->update_meta( $uuid, $meta );
t_eq( $sender->deliver( $uuid, $now ), 'failed', 'other failures still give up after ' . SQF_Sender::MAX_ATTEMPTS . ' attempts not counting 401s' );
$sout->remove_submission( $uuid );

// Damaged local copy: never sent.
list( $uuid, $ref ) = $new();
$first = json_decode( file_get_contents( $sbase . '/submissions/' . $uuid . '/submission.json' ), true )['files'][0];
file_put_contents( $sbase . '/submissions/' . $uuid . '/files/' . $first['stored_name'], 'changed' );
$calls = array();
t_eq( $sender->deliver( $uuid, $now ), 'failed', 'a file that no longer matches its SHA-256 is not sent' );
t_ok( array() === $calls && 'local_file_damaged' === $sout->find( $uuid )['last_error'], 'nothing sent; reason recorded' );

// Locking: two runs never send the same application at once.
list( $uuid, $ref ) = $new();
$held  = $sout->lock( $uuid );
$calls = array();
t_eq( $sender->deliver( $uuid, $now ), 'locked', 'a submission being delivered is skipped by a second run' );
t_eq( count( $calls ), 0, 'no request sent while locked' );
$sout->unlock( $held, $uuid );
$answers = array( $ok_reply( $uuid, $ref ) );
t_eq( $sender->deliver( $uuid, $now ), 'delivered', 'delivered once the lock is released' );
$stale_locks = 0;
foreach ( glob( $sbase . '/locks/*.lock' ) as $lock_file ) {
	$stale_locks += null === $sout->submission_dir( basename( $lock_file, '.lock' ) ) ? 1 : 0;
}
t_eq( $stale_locks, 0, 'lock files of delivered submissions are removed' );

// =============================================================================
t_section( 'Sender: failed applications are deleted after 30 days (review 2026-12-04)' );
list( $f_uuid, $f_ref ) = $new();
$answers = array( array( 'code' => 415, 'body' => '' ) );
t_eq( $sender->deliver( $f_uuid, $now ), 'failed', 'a refused application is marked failed' );
t_eq( $sout->find( $f_uuid )['failed_at'], $now, 'the time it failed is recorded' );
t_eq( SQF_Sender::purge_at( $sout->find( $f_uuid ) ), $now + 30 * 86400, 'it is due for deletion 30 days later' );
list( $p_uuid, $p_ref ) = $new(); // A pending one, never deleted by the clean-out.
$p_meta = $sout->find( $p_uuid );
$p_meta['next_attempt_at'] = $now + 86400 * 400;
$sout->update_meta( $p_uuid, $p_meta );
t_eq( $sender->purge_failed( $now + 29 * 86400 ), 0, 'after 29 days: still kept' );
t_ok( null !== $sout->submission_dir( $f_uuid ), '…its folder is still there' );
t_ok( $sender->purge_failed( $now + 30 * 86400 ) >= 1, 'after 30 days: deleted by the delivery run' );
t_ok( null === $sout->submission_dir( $f_uuid ) && ! is_dir( $sbase . '/submissions/' . $f_uuid ), '…folder and files are gone' );
t_ok( null !== $sout->submission_dir( $p_uuid ), 'an application still being delivered is never deleted by the clean-out' );
t_eq( $sender->delete_failed( $p_uuid ), 'not_failed', 'the Delete button refuses an application still being delivered' );
list( $d_uuid, $d_ref ) = $new();
$answers = array( array( 'code' => 400, 'body' => '' ) );
$sender->deliver( $d_uuid, $now );
$held = $sout->lock( $d_uuid );
t_eq( $sender->delete_failed( $d_uuid ), 'locked', 'Delete waits while a delivery is running' );
$sout->unlock( $held, $d_uuid );
t_eq( $sender->delete_failed( $d_uuid ), 'deleted', 'Delete removes a failed application at once' );
t_ok( null === $sout->submission_dir( $d_uuid ), '…and its files' );
t_eq( $sender->delete_failed( $d_uuid ), 'missing', 'a second Delete finds nothing' );
$old = $new(); // Failed before this version: no failed_at, uses the last attempt time.
$o_meta = $sout->find( $old[0] );
$o_meta['status'] = 'failed';
$o_meta['last_attempt_at'] = $now - 31 * 86400;
$sout->update_meta( $old[0], $o_meta );
t_eq( $sender->purge_failed( $now ), 1, 'an older failed application (no failed_at) is deleted 30 days after its last attempt' );
$answers = array( $ok_reply( $p_uuid, $p_ref ) );
$p_meta['next_attempt_at'] = $now;
$sout->update_meta( $p_uuid, $p_meta );
$sender->deliver( $p_uuid, $now );

// =============================================================================
t_section( 'Rate limit: counted per sender, refused tries count too (review 2026-12-04)' );
t_eq( SQF_Rate_Limit::subject( '203.0.113.7' ), '203.0.113.7', 'an IPv4 address is one sender' );
t_eq( SQF_Rate_Limit::subject( '2001:db8:1:2:aaaa::1' ), SQF_Rate_Limit::subject( '2001:db8:1:2:bbbb:cccc:dddd:eeee' ), 'two IPv6 addresses in the same /64 network are one sender' );
t_eq( SQF_Rate_Limit::subject( '2001:db8:1:2::1' ), '2001:db8:1:2::/64', 'IPv6 sender is the /64 network' );
t_ok( SQF_Rate_Limit::subject( '2001:db8:1:3::1' ) !== SQF_Rate_Limit::subject( '2001:db8:1:2::1' ), 'a different /64 is a different sender' );
$c = null;
$ok = 0;
for ( $i = 0; $i < 8; $i++ ) {
	$n = SQF_Rate_Limit::next( $c, 1000 );
	if ( $n ) { $c = $n; ++$ok; }
}
t_eq( $ok, SQF_Config::RATE_LIMIT_MAX, 'at most 5 accepted per hour' );
$c = null;
$tries = 0;
for ( $i = 0; $i < 30; $i++ ) {
	$n = SQF_Rate_Limit::next( $c, 1000 );
	if ( ! $n ) { break; }
	$n['accepted'] = 0; // Every try refused by the checks: its slot is given back...
	$c = $n;
	++$tries;
}
t_eq( $tries, SQF_Rate_Limit::ATTEMPTS_MAX, '…but refused tries still count: at most 20 tries per hour' );
t_ok( null !== SQF_Rate_Limit::next( $c, 1000 + SQF_Config::RATE_LIMIT_WINDOW ), 'the count starts again after an hour' );

// =============================================================================
t_section( 'Uploads: very large pictures are refused before decoding (review 2026-12-04)' );
t_ok( SQF_Uploads::fits_in_memory( 4000, 3000, 256 * 1024 * 1024 ), 'a 12 MP phone photo fits in 256 MB' );
t_ok( ! SQF_Uploads::fits_in_memory( 8000, 6000, 128 * 1024 * 1024 ), 'a 48 MP photo does not fit in 128 MB: refused with a message, no crash' );
t_ok( SQF_Uploads::fits_in_memory( 8000, 6000, -1 ), 'no memory limit: always fits' );
t_eq( array( SQF_Uploads::to_bytes( '128M' ), SQF_Uploads::to_bytes( '1G' ), SQF_Uploads::to_bytes( '-1' ) ), array( 134217728, 1073741824, -1 ), 'PHP memory settings read correctly (128M, 1G, -1)' );

// =============================================================================
t_section( 'Sender: receipts (resubmitting the same form after delivery)' );
list( $uuid, $ref ) = $new();
$answers = array( $ok_reply( $uuid, $ref ) );
t_eq( $sender->deliver( $uuid, $now ), 'delivered', 'setup: delivered' );
$receipt = $sout->find_delivered( $uuid );
t_ok( is_array( $receipt ) && $receipt['reference'] === $ref && $receipt['delivered_at'] === $now, 'a receipt with the reference is kept after confirmation' );
t_eq( array_keys( (array) $receipt ), array( 'submission_uuid', 'reference', 'fingerprint', 'job_title', 'submitted_at', 'delivered_at' ), 'the receipt holds identifiers and times only (no applicant data)' );
t_eq( substr( sprintf( '%o', fileperms( $sbase . '/delivered/' . $uuid . '.json' ) ), -4 ), '0600', 'receipt file is private (0600)' );
$again = $sout->store( $uuid, 'fp-' . $uuid, $record, $files, $copy, $utc );
t_ok( 'duplicate' === $again['status'] && $ref === $again['meta']['reference'], 'same form submitted again after delivery: same reference, reported as a duplicate' );
t_ok( null === $sout->submission_dir( $uuid ), 'and nothing is stored or queued again' );
t_eq( $sout->store( $uuid, 'fp-someone-else', $record, $files, $copy, $utc )['status'], 'uuid_conflict', 'a different applicant with the same token still gets a new ID' );
t_eq( $sender->deliver( $uuid, $now ), 'missing', 'nothing left to send for a delivered application' );
t_eq( count( glob( $sbase . '/delivered/.receipt-*' ) ), 0, 'receipts are written atomically (no temporary files left)' );
t_eq( $sout->purge_receipts( $now + SQF_Outbox::RECEIPT_TTL - 1 ), 0, 'receipts are kept for 2 days (outliving the 24-hour form token)' );
$sender->deliver_due( $now + SQF_Outbox::RECEIPT_TTL + 1 );
t_ok( null === $sout->find_delivered( $uuid ), 'the delivery run purges receipts older than 2 days' );

// =============================================================================
t_section( 'Sender: each request is signed when it is sent, not when the batch started' );
// Review 2026-12-04: a batch of large applications can take over 5 minutes;
// signing every request with the batch start made the last ones "too old".
foreach ( $sout->uuids() as $old_uuid ) {
	$sout->remove_submission( $old_uuid );
}
list( $u1, $r1 ) = $new();
list( $u2, $r2 ) = $new();
$calls   = array();
$answers = array(
	function ( $args ) use ( $ok_reply, $sbase, &$u1, &$r1, &$u2, &$r2 ) { return false !== strpos( $args['body'], $u1 ) ? $ok_reply( $u1, $r1 ) : $ok_reply( $u2, $r2 ); },
	function ( $args ) use ( $ok_reply, &$u1, &$r1, &$u2, &$r2 ) { return false !== strpos( $args['body'], $u1 ) ? $ok_reply( $u1, $r1 ) : $ok_reply( $u2, $r2 ); },
);
$clock = array( $now, $now + 400, $now + 400, $now + 401 ); // The first request took 400 seconds.
$counts = $sender->deliver_due( $now );
$clock  = null;
t_eq( $counts['delivered'] ?? 0, 2, 'both applications in the batch delivered' );
t_eq( $calls[0]['args']['headers']['X-Recruitment-Timestamp'], (string) $now, 'first request stamped when it was sent' );
t_eq( $calls[1]['args']['headers']['X-Recruitment-Timestamp'], (string) ( $now + 400 ), 'second request stamped 400 s later, when it was sent' );
t_ok( hash_equals( hash_hmac( 'sha256', ( $now + 400 ) . '.' . $calls[1]['args']['body'], $secret ), $calls[1]['args']['headers']['X-Recruitment-Signature'] ), 'and signed with that time' );

// =============================================================================
t_section( 'Sender: retry wait counts from the end of a slow attempt' );
list( $uuid, $ref ) = $new();
$ticks   = array( 1000, 1100 ); // The request took 100 seconds (dashboard hanging).
$slow    = new SQF_Sender( $sout, 'https://dashboard.example.test/api/method/recruitment_dashboard.api.ingest', $secret, $transport, function () { return 0.5; }, function () use ( &$ticks ) { return array_shift( $ticks ); } );
$answers = array( array( 'error' => 'http_request_failed' ) );
t_eq( $slow->deliver( $uuid, $now ), 'retry', 'a timed-out request is retried' );
$meta = $sout->find( $uuid );
t_eq( $meta['last_attempt_at'], $now, 'attempt start recorded' );
t_eq( $meta['next_attempt_at'], $now + 100 + SQF_Sender::retry_delay( 1, 0.5 ), 'next try is a full retry delay after the attempt ended, not after it started' );
$sout->remove_submission( $uuid );

// meta.json writes are atomic (no temporary files left behind).
t_eq( count( glob( $sbase . '/submissions/*/.meta-*' ) ), 0, 'no partial meta.json files left' );

// Logs: codes and identifiers only.
$log_text = (string) @file_get_contents( $slog );
t_ok( false !== strpos( $log_text, 'event=delivered' ) && false !== strpos( $log_text, 'event=delivery_retry' ) && false !== strpos( $log_text, 'event=delivery_failed' ), 'delivery events are logged' );
$pii_found = array();
foreach ( array( 'Testkumari', 'example.test', '9876543210', '122001', 'Fake Street', '1994-05-17', $secret ) as $pii ) {
	if ( false !== stripos( $log_text, $pii ) ) {
		$pii_found[] = $pii === $secret ? '(secret)' : $pii;
	}
}
t_ok( array() === $pii_found, 'delivery log contains no applicant data and no secret', implode( ', ', $pii_found ) );
@unlink( $slog );
ini_restore( 'error_log' );
exec( 'rm -rf ' . escapeshellarg( $sbase ) );

exec( 'rm -rf ' . escapeshellarg( $base ) . ' ' . escapeshellarg( $web ) );
t_finish();
