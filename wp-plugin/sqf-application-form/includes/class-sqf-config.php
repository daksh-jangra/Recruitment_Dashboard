<?php
/**
 * Static configuration: positions, states, declaration text, limits.
 *
 * Positions are fake samples for local development. The real list is entered
 * from the live Careers page once HR confirms it (spec section 3, question 1).
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Config {

	const FORM_VERSION        = 'form-spec-2026-12-09';
	const DECLARATION_VERSION = 'decl-2026-12-v1';

	const DECLARATION_TEXT = 'I declare that the information I have given in this application and the documents I have uploaded are true, complete, and correct to the best of my knowledge. I understand that if any information is found to be false or misleading, my application may be rejected or, if I am appointed, my appointment may be cancelled. I consent to Sequoia Fitness and Sports Technology using this information and these documents to assess my application.';

	const TALENT_POOL_TEXT = 'Keep my application on file for 24 months for other suitable openings.';

	/** Spec section 9: 5 MB means 5,000,000 bytes (matches the ingest contract). */
	const MAX_FILE_BYTES     = 5000000;
	const MAX_TOTAL_BYTES    = 40000000; // Raised from 20 MB with the proof uploads (2026-12-03).
	// CV + photo + 6 qualification proofs + 5 additional + 10 job proofs + signature = 24.
	const MAX_FILES          = 25;
	const MAX_SIGNATURE_DATA = 1000000; // Base64 data URL from the drawing pad.

	const MAX_ADDITIONAL_QUALIFICATIONS = 5;
	const MAX_EXPERIENCE_ROWS           = 10;
	const VISIBLE_EXPERIENCE_ROWS       = 2; // The rest open with "+ Add experience".

	/** Proof uploaded under each qualification and job (2026-12-03). */
	const PROOF_TYPES = array( 'pdf', 'jpg', 'png' );

	const MIN_AGE = 18;
	const MAX_AGE = 70;

	const TOKEN_LIFETIME     = 86400; // 24 hours.
	const RATE_LIMIT_MAX     = 5;     // Accepted submissions per IP...
	const RATE_LIMIT_WINDOW  = 3600;  // ...per hour.
	const CONFIRMATION_TTL   = 1800;  // Confirmation can be re-shown for 30 minutes.

	const MAX_CTC_LPA = 1000; // Lakh rupees per annum (= ₹10 crore).

	const TIMEZONE = 'Asia/Kolkata';

	/**
	 * Positions keyed by ID, taken from the live Careers page
	 * (https://seqfast.com/?page_id=55452) on 2026-12-01. HR still has to
	 * confirm the list — see docs/positions_from_live_site.md.
	 *
	 * category: academic | sports | operations | technology
	 * bed_ctet: hidden | optional | required
	 * pg_required: Post graduation required (spec question 12; default false)
	 * min_age / max_age: optional, in completed years on the application date.
	 *   "Below 40" on the Careers page is max_age 39. Default MIN_AGE–MAX_AGE.
	 *
	 * @return array<string, array<string, mixed>>
	 */
	public static function jobs() {
		$jobs = array();
		$add  = static function ( $id, $title, $category, array $extra = array() ) use ( &$jobs ) {
			$jobs[ $id ] = array_merge(
				array(
					'title'       => $title,
					'category'    => $category,
					'bed_ctet'    => 'hidden',
					'pg_required' => false,
					'open'        => true,
				),
				$extra
			);
		};

		// Academics (18).
		$teaching = array(
			'pgt-physical-education' => 'PGT (Physical Education)',
			'pgt-political-science'  => 'PGT (Political Science)',
			'pgt-history'            => 'PGT (History)',
			'pgt-commerce'           => 'PGT (Commerce / Business Studies / Accountancy)',
			'pgt-hindi'              => 'PGT (Hindi)',
			'pgt-english'            => 'PGT (English)',
			'tgt-drawing'            => 'TGT (Drawing)',
			'tgt-social-studies'     => 'TGT (Social Studies)',
			'tgt-math'               => 'TGT (Math)',
			'tgt-science'            => 'TGT (Science)',
			'tgt-computer-science'   => 'TGT (Computer Science)',
			'tgt-hindi'              => 'TGT (Hindi)',
			'tgt-english'            => 'TGT (English)',
		);
		foreach ( $teaching as $id => $title ) {
			$add( $id, $title, 'academic', array( 'bed_ctet' => 'required' ) );
		}
		$add( 'yoga-teacher', 'Yoga Teacher', 'academic', array( 'bed_ctet' => 'optional' ) );
		$add( 'warden-female', 'Warden (Female)', 'academic', array( 'bed_ctet' => 'optional' ) );
		$add( 'warden-male', 'Warden (Male)', 'academic', array( 'bed_ctet' => 'optional' ) );
		$add( 'lab-assistant', 'Lab Assistant', 'academic', array( 'bed_ctet' => 'optional' ) );
		$add( 'project-lead', 'Project Lead', 'academic', array( 'bed_ctet' => 'optional' ) );

		// Sports (36): Head Coach below 60, Coach below 45, Assistant Coach below 40.
		$sports = array(
			'archery'       => 'Archery',
			'athletics'     => 'Athletics',
			'badminton'     => 'Badminton',
			'boxing'        => 'Boxing',
			'lawn-tennis'   => 'Lawn Tennis',
			'shooting'      => 'Shooting',
			'swimming'      => 'Swimming',
			'table-tennis'  => 'Table Tennis',
			'weightlifting' => 'Weightlifting',
			'wrestling'     => 'Wrestling',
		);
		foreach ( $sports as $slug => $sport ) {
			$add( 'head-coach-' . $slug, 'Head Coach - ' . $sport, 'sports', array( 'max_age' => 59 ) );
			$add( 'coach-' . $slug, $sport . ' Coach', 'sports', array( 'max_age' => 44 ) );
			$add( 'assistant-coach-' . $slug, $sport . ' Assistant Coach', 'sports', array( 'max_age' => 39 ) );
		}
		$add( 'gym-instructor', 'Gym Instructor', 'sports', array( 'max_age' => 34 ) );
		$add( 'swimming-lifeguard', 'Swimming Lifeguard', 'sports', array( 'max_age' => 34 ) );
		$add( 'strength-conditioning-trainer', 'Strength & Conditioning Trainer', 'sports', array( 'max_age' => 34 ) );
		$add( 'sports-nutritionist', 'Sports Nutritionist', 'sports', array( 'max_age' => 44 ) );
		$add( 'physiotherapist', 'Physiotherapist', 'sports', array( 'max_age' => 44 ) );
		$add( 'multi-tasking-staff', 'Multi-Tasking Staff (Grounds Man / Support Staff)', 'sports', array( 'min_age' => 18, 'max_age' => 25 ) );

		// Operations (3) — listed under Sports on the Careers page; category to be confirmed by HR.
		$add( 'sales-marketing', 'Sales and Marketing', 'operations' );
		$add( 'executive-assistant', 'Executive Assistant', 'operations' );
		$add( 'regional-manager', 'Regional Manager', 'operations' );

		// Technology (7).
		$add( 'illustrator-curriculum', 'Illustrator - Curriculum Development (Class 6-12)', 'technology' );
		$add( 'java-developer', 'Java Developer', 'technology' );
		$add( 'dotnet-core-developer', 'Dot Net Core Developer', 'technology' );
		$add( 'angular-developer', 'Angular Developer', 'technology' );
		$add( 'android-developer', 'Android Developer', 'technology' );
		$add( 'react-native-developer', 'React Native Developer', 'technology' );
		$add( 'ios-developer', 'iOS Developer', 'technology' );

		if ( function_exists( 'apply_filters' ) ) {
			$jobs = apply_filters( 'sqf_jobs', $jobs );
		}
		return $jobs;
	}

	/** Display names for the position groups, in drop-down order. */
	public static function categories() {
		return array(
			'academic'   => 'Academics',
			'sports'     => 'Sports',
			'operations' => 'Operations',
			'technology' => 'Technology',
		);
	}

	/**
	 * The teams on the company careers page (seqfast.com/new_data, 2026-12-16)
	 * and the posts under each. When someone clicks "Apply for this team",
	 * the page asks the form to list only that team's posts. A post may sit
	 * in no team; it still shows under "Show all posts".
	 *
	 * @return array<string, array{label: string, jobs: string[]}>
	 */
	public static function teams() {
		$sports = array( 'archery', 'athletics', 'badminton', 'boxing', 'lawn-tennis', 'shooting', 'swimming', 'table-tennis', 'weightlifting', 'wrestling' );
		$pe     = array(
			'pgt-physical-education', 'pgt-political-science', 'pgt-history', 'pgt-commerce', 'pgt-hindi', 'pgt-english',
			'tgt-drawing', 'tgt-social-studies', 'tgt-math', 'tgt-science', 'tgt-computer-science', 'tgt-hindi', 'tgt-english',
			'yoga-teacher',
		);
		foreach ( $sports as $sport ) {
			$pe[] = 'head-coach-' . $sport;
			$pe[] = 'coach-' . $sport;
			$pe[] = 'assistant-coach-' . $sport;
		}
		$pe = array_merge( $pe, array( 'gym-instructor', 'swimming-lifeguard', 'strength-conditioning-trainer', 'sports-nutritionist', 'physiotherapist' ) );
		return array(
			'software'   => array( 'label' => 'Software engineering', 'jobs' => array( 'java-developer', 'dotnet-core-developer', 'angular-developer' ) ),
			'mobile'     => array( 'label' => 'Mobile development', 'jobs' => array( 'android-developer', 'react-native-developer', 'ios-developer' ) ),
			'data'       => array( 'label' => 'Data and analytics', 'jobs' => array() ),
			'video'      => array( 'label' => 'Video and animation', 'jobs' => array( 'illustrator-curriculum' ) ),
			'pe'         => array( 'label' => 'PE teachers and coaches', 'jobs' => $pe ),
			'programmes' => array( 'label' => 'Programmes and field operations', 'jobs' => array( 'project-lead', 'executive-assistant' ) ),
			'crm'        => array( 'label' => 'Customer Relationship Managers', 'jobs' => array() ),
			'sales'      => array( 'label' => 'Regional Sales Managers', 'jobs' => array( 'regional-manager', 'sales-marketing' ) ),
			'support'    => array( 'label' => 'Hostel and support staff', 'jobs' => array( 'warden-female', 'warden-male', 'lab-assistant', 'multi-tasking-staff' ) ),
		);
	}

	/** @return array{0: int, 1: int} Minimum and maximum age for a job. */
	public static function age_range( array $job ) {
		return array(
			isset( $job['min_age'] ) ? (int) $job['min_age'] : self::MIN_AGE,
			isset( $job['max_age'] ) ? (int) $job['max_age'] : self::MAX_AGE,
		);
	}

	/** @return array<string, array<string, mixed>> */
	public static function open_jobs() {
		return array_filter(
			self::jobs(),
			static function ( $job ) {
				return ! empty( $job['open'] );
			}
		);
	}

	/** India's 28 states and 8 union territories. */
	public static function states() {
		return array(
			'Andhra Pradesh', 'Arunachal Pradesh', 'Assam', 'Bihar', 'Chhattisgarh', 'Goa', 'Gujarat',
			'Haryana', 'Himachal Pradesh', 'Jharkhand', 'Karnataka', 'Kerala', 'Madhya Pradesh',
			'Maharashtra', 'Manipur', 'Meghalaya', 'Mizoram', 'Nagaland', 'Odisha', 'Punjab',
			'Rajasthan', 'Sikkim', 'Tamil Nadu', 'Telangana', 'Tripura', 'Uttar Pradesh',
			'Uttarakhand', 'West Bengal',
			'Andaman and Nicobar Islands', 'Chandigarh', 'Dadra and Nagar Haveli and Daman and Diu',
			'Delhi', 'Jammu and Kashmir', 'Ladakh', 'Lakshadweep', 'Puducherry',
		);
	}

	public static function notice_periods() {
		return array( 'Immediate', '15 days', '30 days', '60 days', '90 days', 'More than 90 days' );
	}

	/**
	 * Fixed qualification rows, in display order. 'fixed_name' rows have a
	 * server-set qualification name. In the education table (2026-12-09)
	 * 'short' is the text in the Qualification column and 'degree' says what
	 * the Degree / Stream column holds: null (nothing), 'name' (the degree,
	 * sent as the qualification) or 'subjects' (the stream or CTET paper, sent
	 * as subjects; the separate Subjects box was removed).
	 */
	public static function qualification_rows() {
		return array(
			'class_x'         => array( 'label' => 'Class X', 'short' => '10th', 'fixed_name' => 'Class X', 'teaching' => false, 'degree' => null ),
			'class_xii'       => array( 'label' => 'Class XII / Diploma', 'short' => '12th', 'note' => 'or Diploma', 'fixed_name' => 'Class XII / Diploma', 'teaching' => false, 'degree' => 'subjects', 'degree_label' => 'Stream', 'degree_hint' => 'e.g. Science (PCM)' ),
			'graduation'      => array( 'label' => 'Graduation', 'short' => 'Graduation', 'fixed_name' => null, 'teaching' => false, 'degree' => 'name', 'degree_label' => 'Degree', 'degree_hint' => 'e.g. B.Sc. Maths' ),
			'post_graduation' => array( 'label' => 'Post graduation', 'short' => 'Post graduation', 'fixed_name' => null, 'teaching' => false, 'degree' => 'name', 'degree_label' => 'Degree', 'degree_hint' => 'e.g. M.Sc. Maths' ),
			'bed'             => array( 'label' => 'B.Ed.', 'short' => 'B.Ed.', 'fixed_name' => 'B.Ed.', 'teaching' => true, 'degree' => null ),
			'ctet'            => array( 'label' => 'CTET', 'short' => 'CTET', 'fixed_name' => 'CTET', 'teaching' => true, 'degree' => 'subjects', 'degree_label' => 'Paper', 'degree_hint' => 'e.g. Paper II, Maths' ),
		);
	}

	/** Choices in the Qualification list of an added row (2026-12-09). */
	public static function additional_kinds() {
		return array( 'Diploma', 'Post graduation', 'M.Phil.', 'Ph.D.', 'Certificate course', 'Other' );
	}

	/**
	 * Document slots in the Documents section. Each slot has 1 or 2 inputs
	 * named "{slot}" or "{slot}_1", "{slot}_2". Mark sheets, certificates and
	 * job proofs are uploaded under each qualification and job instead
	 * (proof_slot()); the old "mark sheets", "degree", "B.Ed./CTET" and
	 * "experience letters" slots were removed on 2026-12-03.
	 *
	 * required: always | academic | bed_ctet_required | never
	 */
	public static function document_slots() {
		return array(
			'doc_cv'    => array( 'label' => 'CV / résumé', 'types' => array( 'pdf' ), 'count' => 1, 'required' => 'always' ),
			'doc_photo' => array( 'label' => 'Recent photograph', 'types' => array( 'jpg', 'png' ), 'count' => 1, 'required' => 'always' ),
		);
	}

	/**
	 * Slot name sent to the dashboard for the proof of one row:
	 * "proof_class_x" … "proof_ctet" for the fixed qualifications,
	 * "proof_additional_1" … "_5" and "proof_experience_1" … "_10" for the
	 * additional qualifications and jobs, numbered in the order they are sent.
	 */
	public static function proof_slot( $kind, $key_or_number ) {
		if ( 'qualification' === $kind ) {
			return 'proof_' . $key_or_number;
		}
		return ( 'additional' === $kind ? 'proof_additional_' : 'proof_experience_' ) . (int) $key_or_number;
	}

	/** Every proof slot name the dashboard accepts. */
	public static function proof_slots() {
		$slots = array();
		foreach ( array_keys( self::qualification_rows() ) as $key ) {
			$slots[] = self::proof_slot( 'qualification', $key );
		}
		for ( $i = 1; $i <= self::MAX_ADDITIONAL_QUALIFICATIONS; $i++ ) {
			$slots[] = self::proof_slot( 'additional', $i );
		}
		for ( $i = 1; $i <= self::MAX_EXPERIENCE_ROWS; $i++ ) {
			$slots[] = self::proof_slot( 'experience', $i );
		}
		return $slots;
	}

	/** Input names for a document slot. */
	public static function slot_inputs( $slot ) {
		$count = self::document_slots()[ $slot ]['count'];
		if ( 1 === $count ) {
			return array( $slot );
		}
		$names = array();
		for ( $i = 1; $i <= $count; $i++ ) {
			$names[] = $slot . '_' . $i;
		}
		return $names;
	}
}
