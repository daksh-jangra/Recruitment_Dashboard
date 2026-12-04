<?php
/**
 * Delivers stored applications from the private outbox to the HR dashboard
 * (docs/ingest_api.md). Pure PHP: the HTTP call, the clock and randomness
 * are passed in, so it can be unit-tested without WordPress.
 *
 * For each submission:
 *   1. take its lock (two cron runs never send the same one at once);
 *   2. check every file still matches the SHA-256 in submission.json;
 *   3. send submission.json (byte for byte) and the files as one signed
 *      multipart request: HMAC-SHA256(secret, timestamp + "." + body);
 *   4. only if the reply names the same submission UUID and reference,
 *      delete the local copy and its files;
 *   5. otherwise record the outcome in meta.json: retry later with
 *      exponential backoff, or stop and wait for a manual resend.
 *
 * Logs carry only codes, UUIDs and references, never applicant data.
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Sender {

	// Failed applications (refused by the dashboard, or given up) are deleted this
	// long after they failed, with their files (review 2026-12-04: personal data
	// must not stay on the website server for ever). HR was alerted at the time.
	const FAILED_KEEP_DAYS = 30;

	const MAX_ATTEMPTS = 15;      // About 45 hours of retries in total.
	const BASE_DELAY   = 60;      // Seconds before the first retry...
	const MAX_DELAY    = 21600;   // ...doubling up to 6 hours.
	const BATCH_LIMIT  = 20;      // Deliveries per cron run.
	const TIMEOUT      = 60;      // Seconds per request.
	const MIN_SECRET_BYTES = 32;

	/** Refusals that retrying cannot fix: wait for an administrator. */
	const PERMANENT_HTTP = array( 400, 409, 413, 415, 422 );

	/** @var SQF_Outbox */
	private $outbox;
	/** @var string */
	private $url;
	/** @var string */
	private $secret;
	/** @var callable fn(string $url, array $args): array{code?: int, body?: string, error?: string} */
	private $transport;
	/** @var callable fn(): float in [0, 1) */
	private $random;
	private $clock;
	/** @var callable|null fn(string $reference, string $reason): void, called when an application fails for good. */
	private $on_failed;

	/**
	 * @param callable|null $clock Returns the current Unix time (tests pass a fake).
	 */
	public function __construct( SQF_Outbox $outbox, $url, $secret, callable $transport, callable $random = null, callable $clock = null ) {
		$this->outbox    = $outbox;
		$this->url       = $url;
		$this->secret    = $secret;
		$this->transport = $transport;
		$this->random    = $random ?: static function () {
			return random_int( 0, PHP_INT_MAX - 1 ) / PHP_INT_MAX;
		};
		$this->clock     = $clock ?: 'time';
	}

	/**
	 * Called once when an application fails for good (refused by the
	 * dashboard, damaged, or given up), with its reference and reason code
	 * only, so someone can be told (SQF_Delivery::alert_failed).
	 */
	public function on_failed( callable $callback ) {
		$this->on_failed = $callback;
		return $this;
	}

	/**
	 * Checks the delivery settings.
	 *
	 * @return string|null Error code, or null when usable.
	 */
	public static function config_error( $url, $secret, $allow_http = false ) {
		if ( ! is_string( $url ) || '' === $url ) {
			return 'url_missing';
		}
		$parts = parse_url( $url ); // phpcs:ignore
		if ( ! is_array( $parts ) || empty( $parts['scheme'] ) || empty( $parts['host'] ) || isset( $parts['user'] ) || isset( $parts['pass'] ) || isset( $parts['fragment'] ) ) {
			return 'url_invalid';
		}
		$scheme = strtolower( $parts['scheme'] );
		if ( 'https' !== $scheme && ! ( 'http' === $scheme && $allow_http ) ) {
			return 'url_not_https';
		}
		if ( ! is_string( $secret ) || '' === $secret ) {
			return 'secret_missing';
		}
		if ( strlen( $secret ) < self::MIN_SECRET_BYTES ) {
			return 'secret_too_short';
		}
		return null;
	}

	/** Seconds to wait after the given number of failed attempts (with ±20% jitter). */
	public static function retry_delay( $attempts, $random ) {
		$delay = min( self::MAX_DELAY, self::BASE_DELAY * ( 2 ** max( 0, min( 20, $attempts - 1 ) ) ) );
		return (int) max( self::BASE_DELAY, round( $delay * ( 0.8 + 0.4 * $random ) ) );
	}

	/**
	 * Delivers every pending submission that is due.
	 *
	 * @return array<string, int> Count per outcome code.
	 */
	public function deliver_due( $now ) {
		$this->outbox->purge_receipts( $now );
		$this->purge_failed( $now );
		$counts = array();
		$sent   = 0;
		foreach ( $this->outbox->uuids() as $uuid ) {
			$meta = $this->outbox->find( $uuid );
			if ( ! $meta || 'pending' !== self::status( $meta ) || (int) ( $meta['next_attempt_at'] ?? 0 ) > $now ) {
				continue;
			}
			if ( $sent >= self::BATCH_LIMIT ) {
				break; // The rest go in the next run.
			}
			$result            = $this->deliver( $uuid, $now );
			$counts[ $result ] = ( $counts[ $result ] ?? 0 ) + 1;
			++$sent;
		}
		return $counts;
	}

	/** When a failed submission is deleted automatically (unix time). */
	public static function purge_at( array $meta ) {
		$failed = (int) ( $meta['failed_at'] ?? $meta['last_attempt_at'] ?? 0 );
		return $failed + self::FAILED_KEEP_DAYS * 86400;
	}

	/**
	 * Deletes failed submissions FAILED_KEEP_DAYS after they failed.
	 *
	 * @return int How many were deleted.
	 */
	public function purge_failed( $now ) {
		$removed = 0;
		foreach ( $this->outbox->uuids() as $uuid ) {
			$meta = $this->outbox->find( $uuid );
			if ( $meta && 'failed' === self::status( $meta ) && self::purge_at( $meta ) <= $now
				&& 'deleted' === $this->delete_failed( $uuid, 'failed_purged' ) ) {
				++$removed;
			}
		}
		return $removed;
	}

	/**
	 * Deletes one failed submission and its files now (admin "Delete" button,
	 * or the automatic clean-out). Pending ones are never deleted here.
	 *
	 * @return string deleted | not_failed | locked | missing
	 */
	public function delete_failed( $uuid, $event = 'failed_deleted' ) {
		$lock = $this->outbox->lock( $uuid );
		if ( ! $lock ) {
			return 'locked';
		}
		try {
			$meta = $this->outbox->find( $uuid );
			if ( ! $meta ) {
				return 'missing';
			}
			if ( 'failed' !== self::status( $meta ) ) {
				return 'not_failed';
			}
			$this->outbox->remove_submission( $uuid );
		} finally {
			$this->outbox->unlock( $lock, $uuid );
		}
		SQF_Security::log( $event, array( 'uuid' => $uuid, 'reference' => (string) ( $meta['reference'] ?? '' ) ) );
		return 'deleted';
	}

	/**
	 * Sends a failed or pending submission now, starting a fresh retry series.
	 */
	public function resend( $uuid, $now ) {
		$lock = $this->outbox->lock( $uuid );
		if ( ! $lock ) {
			return 'locked';
		}
		try {
			$meta = $this->outbox->find( $uuid );
			if ( ! $meta ) {
				return 'missing';
			}
			$meta['status']          = 'pending';
			$meta['attempts']        = 0;
			$meta['next_attempt_at'] = $now;
			unset( $meta['last_error'], $meta['failed_at'] );
			$this->outbox->update_meta( $uuid, $meta );
		} finally {
			$this->outbox->unlock( $lock, $uuid );
		}
		return $this->deliver( $uuid, $now );
	}

	/**
	 * Delivers one submission if it is pending and due.
	 *
	 * @return string delivered | retry | failed | not_due | locked | missing
	 */
	public function deliver( $uuid, $now ) {
		$lock = $this->outbox->lock( $uuid );
		if ( ! $lock ) {
			return 'locked';
		}
		try {
			// Re-read under the lock: another run may have finished it.
			$meta = $this->outbox->find( $uuid );
			if ( ! $meta ) {
				return 'missing';
			}
			if ( 'pending' !== self::status( $meta ) || (int) ( $meta['next_attempt_at'] ?? 0 ) > $now ) {
				return 'not_due';
			}
			return $this->attempt( $uuid, $meta, $now );
		} finally {
			$this->outbox->unlock( $lock, $uuid );
		}
	}

	// ------------------------------------------------------------------------

	private static function status( array $meta ) {
		return isset( $meta['status'] ) && is_string( $meta['status'] ) ? $meta['status'] : 'pending';
	}

	private function attempt( $uuid, array $meta, $now ) {
		$meta['attempts']        = (int) ( $meta['attempts'] ?? 0 ) + 1;
		$meta['last_attempt_at'] = $now;

		try {
			$request = $this->build_request( $uuid, $meta );
		} catch ( SQF_Outbox_Exception $e ) {
			// The stored copy is damaged; retrying cannot help.
			return $this->finish( $uuid, $meta, 'failed', $e->getMessage() );
		}

		// Signed with the time of THIS request, not the start of the batch:
		// the dashboard refuses signatures older than 5 minutes, and a batch
		// of large applications can take longer than that.
		$started = (int) call_user_func( $this->clock );
		list( $timestamp, $signature ) = self::sign( $request['body'], $this->secret, $started );
		$response = call_user_func(
			$this->transport,
			$this->url,
			array(
				'body'    => $request['body'],
				'headers' => array(
					'Content-Type'            => 'multipart/form-data; boundary=' . $request['boundary'],
					'Accept'                  => 'application/json',
					'X-Recruitment-Timestamp' => $timestamp,
					'X-Recruitment-Signature' => $signature,
				),
				'timeout' => self::TIMEOUT,
			)
		);
		unset( $request );
		// A request can take up to TIMEOUT seconds: count the retry wait from
		// when this attempt ended, not when it started.
		$meta['last_attempt_ended'] = $now + max( 0, (int) call_user_func( $this->clock ) - $started );

		if ( isset( $response['error'] ) ) {
			return $this->finish( $uuid, $meta, 'retry', 'transport_' . self::code_text( $response['error'] ) );
		}
		$code = isset( $response['code'] ) ? (int) $response['code'] : 0;
		if ( 200 === $code ) {
			$reply = self::confirmation( isset( $response['body'] ) ? $response['body'] : '' );
			if ( $reply && hash_equals( $uuid, $reply['submission_uuid'] ) && hash_equals( (string) $meta['reference'], $reply['reference'] ) ) {
				$receipt = $this->outbox->complete( $uuid, $meta, $meta['last_attempt_ended'] );
				SQF_Security::log(
					'delivered',
					array(
						'uuid'      => $uuid,
						'reference' => $meta['reference'],
						'code'      => $reply['status'] . ( $receipt ? '' : '_no_receipt' ),
						'attempt'   => (string) $meta['attempts'],
					)
				);
				return 'delivered';
			}
			// A success reply that does not name this application: keep it.
			return $this->finish( $uuid, $meta, 'retry', 'reply_mismatch' );
		}
		if ( 401 === $code ) {
			// Signature refused (expired stamp after a clock difference, or a
			// secret being changed). Retried, but never counted towards giving
			// up: the application stays until it is delivered or an admin acts.
			$meta['auth_failures'] = (int) ( $meta['auth_failures'] ?? 0 ) + 1;
		}
		$outcome = in_array( $code, self::PERMANENT_HTTP, true ) ? 'failed' : 'retry';
		return $this->finish( $uuid, $meta, $outcome, 'http_' . $code );
	}

	/** Records a failed attempt and when (if ever) to try again. */
	private function finish( $uuid, array $meta, $outcome, $error ) {
		if ( 'retry' === $outcome && $meta['attempts'] - (int) ( $meta['auth_failures'] ?? 0 ) >= self::MAX_ATTEMPTS ) {
			$outcome = 'failed';
			$error  .= '_gave_up';
		}
		$meta['last_error'] = $error;
		if ( 'failed' === $outcome ) {
			$meta['status']    = 'failed';
			$meta['failed_at'] = (int) $meta['last_attempt_at'];
			unset( $meta['next_attempt_at'] );
		} else {
			$meta['status']          = 'pending';
			$from                    = (int) ( $meta['last_attempt_ended'] ?? $meta['last_attempt_at'] );
			$meta['next_attempt_at'] = $from + self::retry_delay( $meta['attempts'], call_user_func( $this->random ) );
		}
		try {
			$this->outbox->update_meta( $uuid, $meta );
		} catch ( SQF_Outbox_Exception $e ) {
			$error .= '_meta_' . $e->getMessage();
		}
		if ( 'failed' === $outcome && $this->on_failed ) {
			try {
				call_user_func( $this->on_failed, isset( $meta['reference'] ) ? (string) $meta['reference'] : '', $error );
			} catch ( Throwable $e ) {
				$error .= '_alert_failed'; // The application is kept either way.
			}
		}
		SQF_Security::log(
			'failed' === $outcome ? 'delivery_failed' : 'delivery_retry',
			array(
				'uuid'      => $uuid,
				'reference' => isset( $meta['reference'] ) ? $meta['reference'] : '',
				'code'      => $error,
				'attempt'   => (string) $meta['attempts'],
			)
		);
		return $outcome;
	}

	/**
	 * Builds the multipart body: "payload" = submission.json exactly as
	 * stored, then one part per file (field = slot, filename = stored name).
	 *
	 * @return array{body: string, boundary: string}
	 */
	public function build_request( $uuid, array $meta ) {
		$dir = $this->outbox->submission_dir( $uuid );
		if ( null === $dir ) {
			throw new SQF_Outbox_Exception( 'submission_missing' );
		}
		$payload = @file_get_contents( $dir . '/submission.json' ); // phpcs:ignore
		$record  = is_string( $payload ) ? json_decode( $payload, true ) : null;
		if (
			! is_array( $record )
			|| ! isset( $record['submission_uuid'], $record['reference'], $record['files'] )
			|| $record['submission_uuid'] !== $uuid
			|| ! isset( $meta['reference'] ) || $record['reference'] !== $meta['reference']
			|| ! is_array( $record['files'] )
		) {
			throw new SQF_Outbox_Exception( 'local_record_invalid' );
		}

		// Proof slots (form 2026-12-03), plus the four removed slots so that an
		// application saved by the earlier form and not yet delivered still goes.
		$slots = array_merge(
			array_keys( SQF_Config::document_slots() ),
			SQF_Config::proof_slots(),
			array( 'doc_marksheet', 'doc_degree', 'doc_bedctet', 'doc_experience', 'signature' )
		);
		$parts = array();
		foreach ( $record['files'] as $file ) {
			if (
				! is_array( $file )
				|| ! isset( $file['slot'], $file['stored_name'], $file['mime'], $file['sha256'] )
				|| ! in_array( $file['slot'], $slots, true )
				|| ! preg_match( '/^[0-9a-f]{32}\.(pdf|jpg|jpeg|png)$/', (string) $file['stored_name'] )
				|| ! in_array( $file['mime'], array_keys( SQF_Uploads::MIME_EXTENSIONS ), true )
			) {
				throw new SQF_Outbox_Exception( 'local_record_invalid' );
			}
			$content = @file_get_contents( $dir . '/files/' . $file['stored_name'] ); // phpcs:ignore
			if ( ! is_string( $content ) || ! hash_equals( (string) $file['sha256'], hash( 'sha256', $content ) ) ) {
				throw new SQF_Outbox_Exception( 'local_file_damaged' );
			}
			$parts[] = array( $file['slot'], $file['stored_name'], $file['mime'], $content );
		}

		$boundary = self::boundary( $payload, $parts );
		$eol      = "\r\n";
		$body     = '--' . $boundary . $eol
			. 'Content-Disposition: form-data; name="payload"' . $eol
			. 'Content-Type: application/json' . $eol . $eol
			. $payload . $eol;
		foreach ( $parts as list( $slot, $name, $mime, $content ) ) {
			$body .= '--' . $boundary . $eol
				. 'Content-Disposition: form-data; name="' . $slot . '"; filename="' . $name . '"' . $eol
				. 'Content-Type: ' . $mime . $eol . $eol
				. $content . $eol;
		}
		$body .= '--' . $boundary . '--' . $eol;
		return array(
			'body'     => $body,
			'boundary' => $boundary,
		);
	}

	/** @return array{0: string, 1: string} Timestamp and hex signature. */
	public static function sign( $body, $secret, $now ) {
		$timestamp = (string) (int) $now;
		return array( $timestamp, hash_hmac( 'sha256', $timestamp . '.' . $body, $secret ) );
	}

	/**
	 * The dashboard's success reply, or null if it is not one.
	 *
	 * @return array{submission_uuid: string, reference: string, status: string}|null
	 */
	public static function confirmation( $body ) {
		$decoded = json_decode( (string) $body, true );
		$message = is_array( $decoded ) && isset( $decoded['message'] ) ? $decoded['message'] : null;
		if (
			! is_array( $message )
			|| ! isset( $message['submission_uuid'], $message['reference'], $message['status'] )
			|| ! is_string( $message['submission_uuid'] ) || ! is_string( $message['reference'] )
			|| ! in_array( $message['status'], array( 'created', 'duplicate' ), true )
		) {
			return null;
		}
		return array(
			'submission_uuid' => $message['submission_uuid'],
			'reference'       => $message['reference'],
			'status'          => $message['status'],
		);
	}

	/** A boundary that occurs in none of the parts. */
	private static function boundary( $payload, array $parts ) {
		for ( $i = 0; $i < 10; $i++ ) {
			$boundary = '----sqf' . bin2hex( random_bytes( 16 ) );
			$clash    = false !== strpos( $payload, $boundary );
			foreach ( $parts as $part ) {
				$clash = $clash || false !== strpos( $part[3], $boundary );
			}
			if ( ! $clash ) {
				return $boundary;
			}
		}
		throw new SQF_Outbox_Exception( 'boundary_failed' );
	}

	private static function code_text( $value ) {
		return substr( preg_replace( '/[^a-z0-9_]/', '', strtolower( (string) $value ) ), 0, 40 );
	}
}
