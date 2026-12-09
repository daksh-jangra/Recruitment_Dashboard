<?php
/**
 * Server-side validation of the text fields (spec sections 3–8, 10, 11).
 *
 * Pure PHP: no WordPress calls, so it can be unit-tested. Input must already
 * be unslashed. Errors are keyed by the HTML id of the field they belong to,
 * in form order, and never contain applicant input.
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Validator {

	/** @var array<string, string> */
	private $errors = array();

	/** @var array<int, array<string, mixed>> Proof uploads the rows sent need. */
	private $proofs = array();

	/** @var DateTimeImmutable */
	private $today;

	/**
	 * @param DateTimeImmutable $today Submission date in IST.
	 */
	public function __construct( DateTimeImmutable $today ) {
		$this->today = $today->setTime( 0, 0 );
	}

	/**
	 * @param array<string, mixed> $post Unslashed POST data.
	 * @return array{errors: array<string, string>, data: array<string, mixed>, job: ?array}
	 */
	public function validate( array $post ) {
		$this->errors = array();
		$this->proofs = array();
		$data         = array();

		// --- A. Position -------------------------------------------------------
		$job_id = $this->scalar( $post, 'job' );
		$jobs   = SQF_Config::open_jobs();
		$job    = null;
		if ( '' === $job_id || ! isset( $jobs[ $job_id ] ) ) {
			$this->error( 'sqf-job', 'Select the position you are applying for.' );
		} else {
			$job         = $jobs[ $job_id ];
			$job['id']   = $job_id;
			$data['job'] = array(
				'id'       => $job_id,
				'title'    => $job['title'],
				'category' => $job['category'],
				'bed_ctet' => $job['bed_ctet'],
			);
		}

		// --- B. Personal details -----------------------------------------------
		$name_msg          = 'Enter your full name using letters, spaces, full stops, apostrophes or hyphens.';
		$data['full_name'] = $this->person_name( $post, 'full_name', 'sqf-full_name', $name_msg, 'Enter your full name.' );

		$dob = $this->date_of_birth( $post, $job );
		if ( $dob ) {
			$data['date_of_birth'] = $dob->format( 'Y-m-d' );
		}

		// Optional since 2026-12-09; an empty box is sent as "".
		$data['father_husband_name'] = '' === $this->collapse( $this->scalar( $post, 'parent_name' ) )
			? ''
			: $this->person_name( $post, 'parent_name', 'sqf-parent_name', "Enter your father's or husband's name using letters, spaces, full stops, apostrophes or hyphens." );

		$mobile = preg_replace( '/[\s-]+/', '', $this->scalar( $post, 'mobile' ) );
		if ( preg_match( '/^(?:\+91|0)?([6-9][0-9]{9})$/', $mobile, $m ) ) {
			$data['mobile'] = '+91' . $m[1];
		} else {
			$this->error( 'sqf-mobile', 'Enter a 10-digit Indian mobile number, for example 98765 43210.' );
		}

		$email = $this->email( $this->scalar( $post, 'email' ) );
		if ( null === $email ) {
			$this->error( 'sqf-email', 'Enter an email address in the format name@example.com.' );
		} else {
			$data['email'] = $email;
			$confirm       = $this->email( $this->scalar( $post, 'email_confirm' ) );
			if ( null === $confirm || strtolower( $confirm ) !== strtolower( $email ) ) {
				$this->error( 'sqf-email_confirm', 'The email addresses do not match.' );
			}
		}

		// --- C. Address ----------------------------------------------------------
		$data['address'] = array(
			'line1' => $this->text( $post, 'addr1', 'sqf-addr1', 1, 200, 'Enter your address.' ),
			'line2' => $this->text( $post, 'addr2', 'sqf-addr2', 0, 200, 'Enter your address.' ),
			'city'  => $this->text( $post, 'city', 'sqf-city', 1, 100, 'Enter your city or town.' ),
		);
		$state = $this->scalar( $post, 'state' );
		if ( in_array( $state, SQF_Config::states(), true ) ) {
			$data['address']['state'] = $state;
		} else {
			$this->error( 'sqf-state', 'Select your state or union territory.' );
		}
		$pin = $this->scalar( $post, 'pin' );
		if ( preg_match( '/^[1-9][0-9]{5}$/', $pin ) ) {
			$data['address']['pin'] = $pin;
		} else {
			$this->error( 'sqf-pin', 'Enter a 6-digit PIN code.' );
		}

		// --- D. Qualifications ---------------------------------------------------
		$data['qualifications'] = $this->qualifications( $post, $job, $dob );

		// --- E. Experience -------------------------------------------------------
		$experience         = $this->experience( $post, $dob );
		$data['fresher']    = $experience['fresher'];
		$data['experience'] = $experience['rows'];
		$data['total_experience_months'] = $experience['total_months'];
		$currently_employed = $experience['current'];

		// --- F. Current employment -------------------------------------------
		// An object, so a fresher's empty answer is {} in the JSON, not [].
		$data['employment'] = (object) $this->employment( $post, $currently_employed );

		// --- H. Declaration (signature is checked with the uploads) ----------
		if ( '1' !== $this->scalar( $post, 'declaration_accept' ) ) {
			$this->error( 'sqf-declaration_accept', 'Tick the box to accept the declaration.' );
		}
		// "Type your full name" was removed on 2026-12-09: the declaration
		// records the full name, so the dashboard's check is unchanged.
		$data['declaration'] = array(
			'version'    => SQF_Config::DECLARATION_VERSION,
			'text'       => SQF_Config::DECLARATION_TEXT,
			'accepted'   => true,
			'typed_name' => isset( $data['full_name'] ) ? $data['full_name'] : '',
		);
		$data['talent_pool_consent'] = '1' === $this->scalar( $post, 'talent_pool' );

		return array(
			'errors' => $this->errors,
			'data'   => $data,
			'job'    => $job,
			// One required proof upload per qualification and job sent (2026-12-03).
			'proofs' => $this->proofs,
		);
	}

	// ------------------------------------------------------------------------
	// Sections
	// ------------------------------------------------------------------------

	private function date_of_birth( array $post, $job = null ) {
		$raw = $this->scalar( $post, 'dob' );
		if ( '' === trim( $raw ) ) {
			$this->error( 'sqf-dob', 'Enter your date of birth.' );
			return null;
		}
		$date = self::parse_date( $raw );
		if ( ! $date || $date >= $this->today ) {
			$this->error( 'sqf-dob', 'Enter your date of birth as a real date, for example 15/08/1995.' );
			return null;
		}
		// Age in completed years on the application date. Each post may set
		// its own range ("Below 40" on the Careers page = at most 39).
		$age = $date->diff( $this->today )->y;
		list( $min, $max ) = is_array( $job ) ? SQF_Config::age_range( $job ) : array( SQF_Config::MIN_AGE, SQF_Config::MAX_AGE );
		if ( $age < $min || $age > $max ) {
			$this->error(
				'sqf-dob',
				is_array( $job ) && ( isset( $job['min_age'] ) || isset( $job['max_age'] ) )
					? "This post is open to applicants aged {$min} to {$max}. Check your date of birth or choose another post."
					: "You must be between {$min} and {$max} years old to apply."
			);
			return null;
		}
		return $date;
	}

	private function qualifications( array $post, $job, $dob ) {
		$rows      = SQF_Config::qualification_rows();
		$submitted = ( isset( $post['q'] ) && is_array( $post['q'] ) ) ? $post['q'] : array();
		$bed_ctet  = $job ? $job['bed_ctet'] : 'optional';
		$category  = $job ? $job['category'] : '';
		$max_year  = (int) $this->today->format( 'Y' ) + 1;
		$result    = array();
		$years     = array();

		foreach ( $rows as $key => $row ) {
			if ( $row['teaching'] && 'hidden' === $bed_ctet ) {
				continue; // Spec 6.2: discarded, never stored.
			}
			$required = false;
			if ( 'class_x' === $key || 'class_xii' === $key ) {
				$required = true;
			} elseif ( 'graduation' === $key ) {
				$required = ( 'academic' === $category );
			} elseif ( 'post_graduation' === $key ) {
				$required = $job && ! empty( $job['pg_required'] );
			} elseif ( $row['teaching'] ) {
				$required = ( 'required' === $bed_ctet );
			}

			$input  = ( isset( $submitted[ $key ] ) && is_array( $submitted[ $key ] ) ) ? $submitted[ $key ] : array();
			$parsed = $this->qualification_row(
				$input,
				'sqf-q-' . $key,
				$row['label'],
				$row['fixed_name'],
				$required,
				$max_year
			);
			if ( $parsed ) {
				$parsed['level'] = $key;
				$result[]        = $parsed;
				$this->add_proof( 'proof_q_' . $key, SQF_Config::proof_slot( 'qualification', $key ), $row['label'] );
				if ( isset( $parsed['passing_year'] ) ) {
					$years[ $key ] = $parsed['passing_year'];
				}
			}
		}

		// Additional qualifications.
		$additional = ( isset( $post['qa'] ) && is_array( $post['qa'] ) ) ? $post['qa'] : array();
		$filled     = 0;
		foreach ( $additional as $index => $input ) {
			if ( ! is_int( $index ) && ! ctype_digit( (string) $index ) ) {
				continue;
			}
			$index = (int) $index;
			if ( $index >= SQF_Config::MAX_ADDITIONAL_QUALIFICATIONS || ! is_array( $input ) ) {
				if ( is_array( $input ) && $this->row_has_values( $input, array( 'kind', 'name', 'board', 'year', 'grade', 'subjects' ) ) ) {
					$this->error( 'sqf-qa-' . ( SQF_Config::MAX_ADDITIONAL_QUALIFICATIONS - 1 ) . '-kind', 'You can add up to 5 additional qualifications.' );
				}
				continue;
			}
			$parsed = $this->qualification_row( $input, 'sqf-qa-' . $index, 'added qualification ' . ( $index + 1 ), null, false, $max_year, true );
			if ( $parsed ) {
				$parsed['level'] = 'additional';
				$result[]        = $parsed;
				++$filled;
				$this->add_proof( 'proof_qa_' . $index, SQF_Config::proof_slot( 'additional', $filled ), 'added qualification ' . ( $index + 1 ) );
			}
		}

		// Spec 6.3 cross-row checks (only when both years are valid).
		$order = array(
			array( 'class_xii', 'class_x', true ),
			array( 'graduation', 'class_xii', false ),
			array( 'post_graduation', 'graduation', false ),
		);
		foreach ( $order as list( $later, $earlier, $strict ) ) {
			if ( isset( $years[ $later ], $years[ $earlier ] ) ) {
				$bad = $strict ? $years[ $later ] <= $years[ $earlier ] : $years[ $later ] < $years[ $earlier ];
				if ( $bad ) {
					$label_later   = $rows[ $later ]['label'];
					$label_earlier = $rows[ $earlier ]['label'];
					$message       = $strict
						? "The passing year for {$label_later} must be later than {$label_earlier}."
						: "The passing year for {$label_later} cannot be earlier than {$label_earlier}.";
					$this->error( 'sqf-q-' . $later . '-year', $message );
				}
			}
		}
		if ( $dob && isset( $years['class_x'] ) && $years['class_x'] < (int) $dob->format( 'Y' ) + 13 ) {
			$this->error( 'sqf-q-class_x-year', 'The passing year for Class X must be at least 13 years after your year of birth.' );
		}

		return $result;
	}

	/**
	 * One education row. Fixed rows send board, year, grade and (12th, CTET)
	 * the stream or paper as "subjects"; graduation-type rows also send the
	 * degree as "name"; added rows (2026-12-09) send a "kind" from
	 * SQF_Config::additional_kinds() and/or the degree name.
	 *
	 * @return array<string, mixed>|null Parsed row, or null when the row is empty.
	 */
	private function qualification_row( array $input, $id, $label, $fixed_name, $required, $max_year, $added = false ) {
		$fields = null === $fixed_name ? array( 'name', 'board', 'year', 'grade', 'subjects' ) : array( 'board', 'year', 'grade', 'subjects' );
		if ( $added ) {
			$fields[] = 'kind';
		}
		if ( ! $this->row_has_values( $input, $fields ) ) {
			if ( $required ) {
				$this->error( $id . '-' . ( null === $fixed_name ? 'name' : 'board' ), "Enter your {$label} details." );
			}
			return null;
		}

		$row = array();
		if ( null !== $fixed_name ) {
			$row['qualification'] = $fixed_name;
		} elseif ( $added ) {
			$row['qualification'] = $this->added_qualification( $input, $id, $label );
		} else {
			$row['qualification'] = $this->text( $input, 'name', $id . '-name', 1, 140, "Enter the degree for {$label}." );
		}
		$row['board_institute_university'] = $this->text( $input, 'board', $id . '-board', 1, 140, "Enter the school, board, college or university for {$label}." );

		$year = $this->scalar( $input, 'year' );
		if ( '' === $year ) {
			$this->error( $id . '-year', "Select the year of passing for {$label}." );
		} elseif ( ! preg_match( '/^[0-9]{4}$/', $year ) || (int) $year < 1950 || (int) $year > $max_year ) {
			$this->error( $id . '-year', "Select a year of passing between 1950 and {$max_year}." );
		} else {
			$row['passing_year'] = (int) $year;
		}

		$grade = $this->collapse( $this->scalar( $input, 'grade' ) );
		if ( '' === $grade ) {
			$this->error( $id . '-grade', "Enter the percentage or grade for {$label}." );
		} elseif ( ! self::valid_grade( $grade ) ) {
			$this->error( $id . '-grade', 'Enter a percentage (0-100), a CGPA such as 8.2/10, or a grade.' );
		} else {
			$row['percentage_grade'] = $grade;
		}

		// The Subjects box was removed on 2026-12-09; 12th sends its stream and
		// CTET its paper here (optional), every other row sends "".
		// Cleaned as before (the old Subjects box), so the dashboard accepts it.
		$row['subjects'] = $this->text( $input, 'subjects', $id . '-subjects', 0, 140, "Check the stream or paper for {$label}.", true );
		return $row;
	}

	/**
	 * The qualification text of an added row: the degree typed, the choice
	 * from the list, or both ("M.Sc. Maths (Post graduation)").
	 */
	private function added_qualification( array $input, $id, $label ) {
		$kind = $this->scalar( $input, 'kind' );
		if ( '' !== $kind && ! in_array( $kind, SQF_Config::additional_kinds(), true ) ) {
			$this->error( $id . '-kind', "Choose the qualification for {$label} from the list." );
			return null;
		}
		$name = $this->text( $input, 'name', $id . '-name', 0, 140, "Enter the degree or course for {$label}." );
		if ( null === $name ) {
			return null;
		}
		if ( '' === $name ) {
			if ( '' === $kind || 'Other' === $kind ) {
				$this->error( '' === $kind ? $id . '-kind' : $id . '-name', "Choose the qualification or type the degree for {$label}." );
				return null;
			}
			return $kind;
		}
		if ( '' === $kind || 'Other' === $kind ) {
			return $name;
		}
		$both = $name . ' (' . $kind . ')';
		return mb_strlen( $both, 'UTF-8' ) <= 140 ? $both : $name;
	}

	private function experience( array $post, $dob ) {
		$fresher = '1' === $this->scalar( $post, 'fresher' );
		$rows_in = ( isset( $post['exp'] ) && is_array( $post['exp'] ) ) ? $post['exp'] : array();
		$fields  = array( 'designation', 'organisation', 'from', 'to' ); // "Post held" removed 2026-12-09.
		$now     = $this->today->modify( 'first day of this month' );
		$min     = $dob ? $dob->modify( '+14 years' )->modify( 'first day of this month' ) : null;

		$rows          = array();
		$current_count = 0;
		$total         = 0;

		foreach ( $rows_in as $index => $input ) {
			if ( ! is_array( $input ) || ( ! is_int( $index ) && ! ctype_digit( (string) $index ) ) ) {
				continue;
			}
			$index = (int) $index;
			if ( ! $this->row_has_values( $input, $fields ) ) {
				continue;
			}
			$n  = $index + 1;
			$id = 'sqf-exp-' . $index;
			if ( $index >= SQF_Config::MAX_EXPERIENCE_ROWS ) {
				$this->error( 'sqf-exp-' . ( SQF_Config::MAX_EXPERIENCE_ROWS - 1 ) . '-designation', 'You can add up to 10 jobs.' );
				continue;
			}
			if ( $fresher ) {
				continue; // Reported once below.
			}

			$row = array(
				'designation'  => $this->text( $input, 'designation', $id . '-designation', 1, 140, "Enter the designation for job {$n}." ),
				'organisation' => $this->text( $input, 'organisation', $id . '-organisation', 1, 140, "Enter the organisation for job {$n}." ),
				'post_held'    => '',
			);
			$current = '1' === $this->scalar( $input, 'current' );
			if ( $current ) {
				++$current_count;
			}

			$from_raw = $this->scalar( $input, 'from' );
			$from     = self::parse_month( $from_raw );
			$to_raw   = $this->scalar( $input, 'to' );
			$to       = $current ? $now : self::parse_month( $to_raw );
			$dates_ok = true;

			if ( '' === $from_raw ) {
				$this->error( $id . '-from', "Enter the start month for job {$n}." );
				$dates_ok = false;
			} elseif ( ! $from || $from > $now ) {
				$this->error( $id . '-from', "Job {$n}: enter a real start month that is not in the future, for example 2021-06." );
				$dates_ok = false;
			} elseif ( $min && $from < $min ) {
				$this->error( $id . '-from', "Job {$n}: the start month must be after your 14th birthday." );
				$dates_ok = false;
			}
			if ( ! $current ) {
				if ( '' === $to_raw ) {
					$this->error( $id . '-to', "Enter the end month for job {$n}, or tick \"Currently working here\"." );
					$dates_ok = false;
				} elseif ( ! $to || $to > $now ) {
					$this->error( $id . '-to', "Job {$n}: the end date must be after the start date and not in the future." );
					$dates_ok = false;
				}
			}
			if ( $dates_ok && $to < $from ) {
				$this->error( $id . '-to', "Job {$n}: the end date must be after the start date and not in the future." );
				$dates_ok = false;
			}

			if ( $dates_ok ) {
				$months              = self::months_inclusive( $from, $to );
				$row['from']         = $from->format( 'Y-m' );
				$row['to']           = $current ? null : $to->format( 'Y-m' );
				$row['current']      = $current;
				$row['total_months'] = $months;
				$row['total']        = self::format_months( $months );
				$total              += $months;
			}
			$rows[] = $row;
			$this->add_proof( 'proof_exp_' . $index, SQF_Config::proof_slot( 'experience', count( $rows ) ), 'job ' . $n, true );
		}

		$any_filled = false;
		foreach ( $rows_in as $input ) {
			if ( is_array( $input ) && $this->row_has_values( $input, $fields ) ) {
				$any_filled = true;
				break;
			}
		}
		if ( $fresher && $any_filled ) {
			$this->error( 'sqf-fresher', 'Untick "I am a fresher" or remove your work experience.' );
		} elseif ( ! $fresher && ! $any_filled ) {
			$this->error( 'sqf-fresher', 'Add your work experience, or tick "I am a fresher".' );
		}
		if ( $current_count > 1 ) {
			$this->error( 'sqf-exp-0-current', 'Only one job can be marked as your current job.' );
		}

		return array(
			'fresher'      => $fresher,
			'rows'         => $fresher ? array() : $rows,
			'total_months' => $fresher ? 0 : $total,
			'current'      => ! $fresher && $current_count > 0,
		);
	}

	private function employment( array $post, $currently_employed ) {
		$result = array();
		// CTC is asked in LPA (lakh rupees per annum): a number such as 6 or 6.5.
		$lpa = function ( $key, $id, $required, $label ) use ( $post, &$result ) {
			$raw = trim( $this->scalar( $post, $key ) );
			if ( '' === $raw ) {
				if ( $required ) {
					$this->error( $id, "Enter your {$label} in lakhs per year, for example 6.5." );
				}
				return;
			}
			if ( ! preg_match( '/^(?:[0-9]{1,4}(?:\.[0-9]{1,2})?|\.[0-9]{1,2})$/', $raw ) || (float) $raw > SQF_Config::MAX_CTC_LPA ) {
				$this->error( $id, "Enter your {$label} as a number in lakhs per year, for example 6.5. Do not type LPA, lakh or ₹." );
				return;
			}
			$result[ $key . '_lpa' ] = round( (float) $raw, 2 );
		};
		$lpa( 'current_ctc', 'sqf-current_ctc', $currently_employed, 'current CTC' );
		// Expected CTC was removed from the form on 2026-12-09.

		$notice = $this->scalar( $post, 'notice_period' );
		if ( '' === $notice ) {
			if ( $currently_employed ) {
				$this->error( 'sqf-notice_period', 'Select your notice period.' );
			}
		} elseif ( in_array( $notice, SQF_Config::notice_periods(), true ) ) {
			$result['notice_period'] = $notice;
		} else {
			$this->error( 'sqf-notice_period', 'Select your notice period.' );
		}
		return $result;
	}

	// ------------------------------------------------------------------------
	// Field helpers
	// ------------------------------------------------------------------------

	/**
	 * Records that this row needs its proof upload.
	 *
	 * @param string $input Name of the file input under the row.
	 * @param string $slot  Slot name sent to the dashboard.
	 * @param string $label Row name used in messages.
	 * @param bool   $job   True for a job (the proof of work), false for a qualification.
	 */
	private function add_proof( $input, $slot, $label, $job = false ) {
		$this->proofs[] = array(
			'input' => $input,
			'slot'  => $slot,
			'label' => $label,
			'job'   => $job,
		);
	}

	private function error( $id, $message ) {
		if ( ! isset( $this->errors[ $id ] ) ) {
			// A label ending in a full stop ("B.Ed.") must not give "B.Ed..".
			$this->errors[ $id ] = preg_replace( '/\.\.$/', '.', $message );
		}
	}

	/** A single string value, or '' for missing/array values. */
	private function scalar( array $source, $key ) {
		if ( ! isset( $source[ $key ] ) || ! is_string( $source[ $key ] ) ) {
			return '';
		}
		return trim( $source[ $key ] );
	}

	private function collapse( $value ) {
		return trim( preg_replace( '/\s+/u', ' ', $value ) ?? '' );
	}

	private function row_has_values( array $input, array $fields ) {
		foreach ( $fields as $field ) {
			if ( '' !== $this->scalar( $input, $field ) ) {
				return true;
			}
		}
		return false;
	}

	/**
	 * Free text: no control characters, no HTML angle brackets, valid UTF-8,
	 * length in characters.
	 */
	private function text( array $source, $key, $id, $min, $max, $message, $multiline = false ) {
		$value = $this->scalar( $source, $key );
		if ( ! self::safe_text( $value, $multiline ) ) {
			$this->error( $id, $message ); // Checked before whitespace is collapsed.
			return null;
		}
		if ( ! $multiline ) {
			$value = $this->collapse( $value );
		} else {
			$value = self::trim_spaces( str_replace( "\r\n", "\n", $value ) );
		}
		$length = mb_strlen( $value, 'UTF-8' );
		if ( '' === $value && 0 === $min ) {
			return '';
		}
		if ( ! self::safe_text( $value, $multiline ) || $length < $min || $length > $max ) {
			if ( '' !== $value && $length > $max ) {
				$message = rtrim( $message, '.' ) . " (maximum {$max} characters).";
			}
			$this->error( $id, $message );
			return null;
		}
		return $value;
	}

	private function person_name( array $source, $key, $id, $message, $empty_message = null ) {
		$raw   = $this->scalar( $source, $key );
		$value = $this->collapse( $raw );
		$len   = mb_strlen( $value, 'UTF-8' );
		if ( '' === $value ) {
			$this->error( $id, $empty_message ?: $message );
			return null;
		}
		if (
			! self::safe_text( $raw )
			|| $len < 2 || $len > 140
			|| ! mb_check_encoding( $value, 'UTF-8' )
			|| ! preg_match( "/^[\\p{L}\\p{M}][\\p{L}\\p{M} .'\\-]*$/u", $value )
		) {
			$this->error( $id, $message );
			return null;
		}
		return $value;
	}

	/**
	 * The dashboard's own email rule (Frappe 15 frappe.utils
	 * EMAIL_MATCH_PATTERN): dot-separated parts of letters, digits and
	 * !#$%&'*+/=?^_`{|}~- before the @ (no dot at the start or end, no two
	 * dots together), and a domain of letters, digits and inner hyphens.
	 * Anything else would pass here but be refused by the dashboard, and the
	 * application would never arrive (review 2026-12-04).
	 */
	const EMAIL_LOCAL  = "[A-Za-z0-9!#$%&'*+\\/=?^_`{|}~-]+(?:\\.[A-Za-z0-9!#$%&'*+\\/=?^_`{|}~-]+)*";
	const EMAIL_DOMAIN = '(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?';

	private function email( $value ) {
		if (
			strlen( $value ) > 140
			|| ! preg_match( '/^(' . self::EMAIL_LOCAL . ')@(' . self::EMAIL_DOMAIN . ')$/D', $value, $m )
			|| strlen( $m[1] ) > 64
		) {
			return null;
		}
		$email = $m[1] . '@' . strtolower( $m[2] );
		if ( function_exists( 'is_email' ) && ! is_email( $email ) ) {
			return null;
		}
		return $email;
	}

	// ------------------------------------------------------------------------
	// Static helpers (unit-tested directly)
	// ------------------------------------------------------------------------

	/**
	 * Removes spaces at the start and end, including the invisible ones that
	 * text copied from Word or a web page often carries (non-breaking space,
	 * line separator, ideographic space...). PHP's trim() only knows ASCII
	 * spaces, while the dashboard (Python str.strip) refuses all of these.
	 */
	public static function trim_spaces( $value ) {
		$space = '[\s\x{85}\x{A0}\x{1680}\x{2000}-\x{200A}\x{2028}\x{2029}\x{202F}\x{205F}\x{3000}]';
		return preg_replace( '/\A' . $space . '+|' . $space . '+\z/u', '', $value ) ?? $value;
	}

	public static function safe_text( $value, $multiline = false ) {
		if ( ! mb_check_encoding( $value, 'UTF-8' ) ) {
			return false;
		}
		$control = $multiline ? '/[\x00-\x09\x0B\x0C\x0E-\x1F\x7F]/' : '/[\x00-\x1F\x7F]/';
		if ( preg_match( $control, $value ) ) {
			return false;
		}
		return false === strpbrk( $value, '<>' );
	}

	/** Accepts YYYY-MM-DD, DD/MM/YYYY or DD-MM-YYYY; rejects impossible dates. */
	public static function parse_date( $raw ) {
		if ( preg_match( '/^([0-9]{4})-([0-9]{2})-([0-9]{2})$/', $raw, $m ) ) {
			list( , $y, $mo, $d ) = $m;
		} elseif ( preg_match( '#^([0-9]{1,2})[/-]([0-9]{1,2})[/-]([0-9]{4})$#', $raw, $m ) ) {
			list( , $d, $mo, $y ) = $m;
		} else {
			return null;
		}
		if ( ! checkdate( (int) $mo, (int) $d, (int) $y ) ) {
			return null;
		}
		return new DateTimeImmutable( sprintf( '%04d-%02d-%02d', $y, $mo, $d ), new DateTimeZone( SQF_Config::TIMEZONE ) );
	}

	/** Accepts YYYY-MM or MM/YYYY; returns the first day of that month. */
	public static function parse_month( $raw ) {
		if ( preg_match( '/^([0-9]{4})-([0-9]{2})$/', $raw, $m ) ) {
			list( , $y, $mo ) = $m;
		} elseif ( preg_match( '#^([0-9]{1,2})[/-]([0-9]{4})$#', $raw, $m ) ) {
			list( , $mo, $y ) = $m;
		} else {
			return null;
		}
		if ( (int) $mo < 1 || (int) $mo > 12 || (int) $y < 1950 ) {
			return null;
		}
		return new DateTimeImmutable( sprintf( '%04d-%02d-01', $y, $mo ), new DateTimeZone( SQF_Config::TIMEZONE ) );
	}

	/** Both months count: Jan–Jan is 1 month, Jan–Dec is 12. */
	public static function months_inclusive( DateTimeImmutable $from, DateTimeImmutable $to ) {
		return ( (int) $to->format( 'Y' ) - (int) $from->format( 'Y' ) ) * 12
			+ ( (int) $to->format( 'n' ) - (int) $from->format( 'n' ) ) + 1;
	}

	public static function format_months( $months ) {
		$years = intdiv( $months, 12 );
		$rest  = $months % 12;
		$parts = array();
		if ( $years ) {
			$parts[] = $years . ( 1 === $years ? ' year' : ' years' );
		}
		if ( $rest || ! $years ) {
			$parts[] = $rest . ( 1 === $rest ? ' month' : ' months' );
		}
		return implode( ' ', $parts );
	}

	/** Percentage 0–100, CGPA x/y with x ≤ y, or grade/result text. */
	public static function valid_grade( $grade ) {
		if ( mb_strlen( $grade, 'UTF-8' ) > 32 ) {
			return false;
		}
		if ( preg_match( '/^([0-9]{1,3}(?:\.[0-9]{1,2})?)\s*%?$/', $grade, $m ) ) {
			return (float) $m[1] <= 100;
		}
		if ( preg_match( '#^([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*/\s*([0-9]{1,2}(?:\.[0-9]{1,2})?)$#', $grade, $m ) ) {
			return (float) $m[2] > 0 && (float) $m[1] <= (float) $m[2];
		}
		return (bool) preg_match( '#^(?=.*[A-Za-z])[A-Za-z0-9+\-./ ]{1,32}$#', $grade );
	}
}
