<?php
/**
 * Static configuration: positions, states, declaration text, limits.
 *
 * Positions are fake samples for local development. The real list is entered
 * from the live Careers page once HR confirms it (spec section 3, question 1).
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Config {

	const FORM_VERSION        = 'form-spec-2026-12-01';
	const DECLARATION_VERSION = 'decl-2026-12-v1-DRAFT';

	const DECLARATION_TEXT = 'I declare that the information I have given in this application and the documents I have uploaded are true, complete, and correct to the best of my knowledge. I understand that if any information is found to be false or misleading, my application may be rejected or, if I am appointed, my appointment may be cancelled. I consent to Sequoia Fitness and Sports Technology using this information and these documents to assess my application.';

	const TALENT_POOL_TEXT = 'Keep my application on file for 12 months for other suitable openings.';

	/** Spec section 9: 5 MB means 5,000,000 bytes (matches the ingest contract). */
	const MAX_FILE_BYTES     = 5000000;
	const MAX_TOTAL_BYTES    = 20000000;
	const MAX_FILES          = 10;
	const MAX_SIGNATURE_DATA = 1000000; // Base64 data URL from the drawing pad.

	const MAX_ADDITIONAL_QUALIFICATIONS = 5;
	const MAX_EXPERIENCE_ROWS           = 10;

	const MIN_AGE = 18;
	const MAX_AGE = 70;

	const TOKEN_LIFETIME     = 86400; // 24 hours.
	const RATE_LIMIT_MAX     = 5;     // Accepted submissions per IP...
	const RATE_LIMIT_WINDOW  = 3600;  // ...per hour.
	const CONFIRMATION_TTL   = 1800;  // Confirmation can be re-shown for 30 minutes.

	const MAX_CTC_LPA = 1000; // Lakh rupees per annum (= ₹10 crore).

	const TIMEZONE = 'Asia/Kolkata';

	/**
	 * Positions keyed by ID.
	 *
	 * category: academic | sports | operations | technology
	 * bed_ctet: hidden | optional | required
	 * pg_required: Post graduation required (spec question 12; default false)
	 *
	 * @return array<string, array<string, mixed>>
	 */
	public static function jobs() {
		$jobs = array(
			'pgt-physics'       => array( 'title' => 'PGT Physics (SAMPLE)', 'category' => 'academic', 'bed_ctet' => 'required', 'pg_required' => false, 'open' => true ),
			'tgt-mathematics'   => array( 'title' => 'TGT Mathematics (SAMPLE)', 'category' => 'academic', 'bed_ctet' => 'required', 'pg_required' => false, 'open' => true ),
			'yoga-teacher'      => array( 'title' => 'Yoga Teacher (SAMPLE)', 'category' => 'academic', 'bed_ctet' => 'optional', 'pg_required' => false, 'open' => true ),
			'hostel-warden'     => array( 'title' => 'Hostel Warden (SAMPLE)', 'category' => 'academic', 'bed_ctet' => 'optional', 'pg_required' => false, 'open' => true ),
			'football-coach'    => array( 'title' => 'Football Coach (SAMPLE)', 'category' => 'sports', 'bed_ctet' => 'hidden', 'pg_required' => false, 'open' => true ),
			'swimming-coach'    => array( 'title' => 'Swimming Coach (SAMPLE)', 'category' => 'sports', 'bed_ctet' => 'hidden', 'pg_required' => false, 'open' => true ),
			'operations-exec'   => array( 'title' => 'Operations Executive (SAMPLE)', 'category' => 'operations', 'bed_ctet' => 'hidden', 'pg_required' => false, 'open' => true ),
			'software-engineer' => array( 'title' => 'Software Engineer (SAMPLE)', 'category' => 'technology', 'bed_ctet' => 'hidden', 'pg_required' => false, 'open' => true ),
			'closed-sample'     => array( 'title' => 'Closed Position (SAMPLE)', 'category' => 'sports', 'bed_ctet' => 'hidden', 'pg_required' => false, 'open' => false ),
		);

		if ( function_exists( 'apply_filters' ) ) {
			$jobs = apply_filters( 'sqf_jobs', $jobs );
		}
		return $jobs;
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
	 * server-set qualification name.
	 */
	public static function qualification_rows() {
		return array(
			'class_x'         => array( 'label' => 'Class X', 'fixed_name' => 'Class X', 'teaching' => false ),
			'class_xii'       => array( 'label' => 'Class XII / Diploma', 'fixed_name' => 'Class XII / Diploma', 'teaching' => false ),
			'graduation'      => array( 'label' => 'Graduation', 'fixed_name' => null, 'teaching' => false ),
			'post_graduation' => array( 'label' => 'Post graduation', 'fixed_name' => null, 'teaching' => false ),
			'bed'             => array( 'label' => 'B.Ed.', 'fixed_name' => null, 'teaching' => true ),
			'ctet'            => array( 'label' => 'CTET', 'fixed_name' => 'CTET', 'teaching' => true ),
		);
	}

	/**
	 * Document slots. Each slot has 1 or 2 inputs named "{slot}" or
	 * "{slot}_1", "{slot}_2".
	 *
	 * required: always | academic | bed_ctet_required | never
	 */
	public static function document_slots() {
		return array(
			'doc_cv'         => array( 'label' => 'CV / résumé', 'types' => array( 'pdf' ), 'count' => 1, 'required' => 'always' ),
			'doc_photo'      => array( 'label' => 'Recent photograph', 'types' => array( 'jpg', 'png' ), 'count' => 1, 'required' => 'always' ),
			'doc_marksheet'  => array( 'label' => 'Class X and XII mark sheets', 'types' => array( 'pdf', 'jpg', 'png' ), 'count' => 2, 'required' => 'academic' ),
			'doc_degree'     => array( 'label' => 'Degree / PG certificates', 'types' => array( 'pdf', 'jpg', 'png' ), 'count' => 2, 'required' => 'never' ),
			'doc_bedctet'    => array( 'label' => 'B.Ed. / CTET certificates', 'types' => array( 'pdf', 'jpg', 'png' ), 'count' => 2, 'required' => 'bed_ctet_required', 'teaching' => true ),
			'doc_experience' => array( 'label' => 'Experience / relieving letters', 'types' => array( 'pdf', 'jpg', 'png' ), 'count' => 2, 'required' => 'never' ),
		);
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
