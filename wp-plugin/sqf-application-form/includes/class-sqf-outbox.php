<?php
/**
 * Private filesystem outbox for accepted applications (spec section 12).
 *
 * Layout under the outbox directory (all 0700 directories, 0600 files):
 *
 *   submissions/<uuid>/submission.json   full record (contains PII)
 *   submissions/<uuid>/meta.json         reference, fingerprint, job, time
 *   submissions/<uuid>/files/<random>.<ext>
 *   refs/<reference>                     reservation, contains the uuid
 *   tmp/                                 staging; renamed into place
 *   locks/<uuid>.lock                    held while a delivery is running
 *
 * Each submission is written to tmp/ and then renamed into submissions/, so
 * a reader never sees a half-written application. SQF_Sender delivers each
 * one to the HR dashboard and then removes it with remove_submission(); the
 * refs/ entry stays so a reference is never issued twice.
 */

defined( 'ABSPATH' ) || exit;

class SQF_Outbox_Exception extends RuntimeException {}

final class SQF_Outbox {

	/** @var string */
	private $dir;

	/**
	 * @param string   $dir      Absolute outbox path.
	 * @param string[] $web_roots Directories the outbox must not be inside.
	 */
	public function __construct( $dir, array $web_roots ) {
		if ( ! is_string( $dir ) || '' === $dir || '/' !== $dir[0] ) {
			throw new SQF_Outbox_Exception( 'outbox_not_configured' );
		}
		$real = realpath( $dir );
		if ( false === $real || ! is_dir( $real ) || ! is_writable( $real ) ) {
			throw new SQF_Outbox_Exception( 'outbox_unavailable' );
		}
		foreach ( $web_roots as $root ) {
			$root_real = $root ? realpath( $root ) : false;
			if ( $root_real && ( $real === $root_real || 0 === strpos( $real . '/', rtrim( $root_real, '/' ) . '/' ) ) ) {
				throw new SQF_Outbox_Exception( 'outbox_inside_web_root' );
			}
		}
		$this->dir = $real;
		foreach ( array( 'submissions', 'refs', 'tmp', 'locks' ) as $sub ) {
			$this->ensure_dir( $this->dir . '/' . $sub );
		}
	}

	/**
	 * Looks up an existing submission by UUID.
	 *
	 * @return array<string, mixed>|null meta.json contents.
	 */
	public function find( $uuid ) {
		if ( ! SQF_Security::is_uuid4( $uuid ) ) {
			return null;
		}
		$meta = $this->dir . '/submissions/' . $uuid . '/meta.json';
		if ( ! is_file( $meta ) ) {
			return null;
		}
		$decoded = json_decode( (string) file_get_contents( $meta ), true );
		return is_array( $decoded ) ? $decoded : null;
	}

	/**
	 * Stores a submission.
	 *
	 * @param string   $uuid        Submission UUID (from the verified token).
	 * @param string   $fingerprint Keyed hash identifying the applicant+job.
	 * @param array    $record      Validated data (reference is added here).
	 * @param array    $files       Validated files from SQF_Uploads.
	 * @param callable $mover       fn(string $from, string $to): bool.
	 * @param DateTimeImmutable $now_utc Submission time.
	 * @return array{status: string, meta: array<string, mixed>}
	 *         status is "stored", "duplicate" (same applicant resubmitted), or
	 *         "uuid_conflict" (UUID used by a different applicant — caller
	 *         must retry with a new UUID).
	 */
	public function store( $uuid, $fingerprint, array $record, array $files, callable $mover, DateTimeImmutable $now_utc ) {
		if ( ! SQF_Security::is_uuid4( $uuid ) ) {
			throw new SQF_Outbox_Exception( 'invalid_uuid' );
		}
		$existing = $this->find( $uuid );
		if ( $existing ) {
			return $this->existing_result( $existing, $fingerprint );
		}

		$ist       = $now_utc->setTimezone( new DateTimeZone( SQF_Config::TIMEZONE ) );
		$reference = $this->reserve_reference( $uuid, $ist );
		$staging   = $this->dir . '/tmp/' . $uuid . '-' . bin2hex( random_bytes( 6 ) );
		$final     = $this->dir . '/submissions/' . $uuid;

		try {
			$this->ensure_dir( $staging );
			$this->ensure_dir( $staging . '/files' );

			$stored_files = array();
			foreach ( $files as $file ) {
				$name   = bin2hex( random_bytes( 16 ) ) . '.' . $file['extension'];
				$target = $staging . '/files/' . $name;
				if ( ! $mover( $file['path'], $target ) ) {
					throw new SQF_Outbox_Exception( 'file_move_failed' );
				}
				chmod( $target, 0600 );
				if ( hash_file( 'sha256', $target ) !== $file['sha256'] ) {
					throw new SQF_Outbox_Exception( 'file_hash_mismatch' );
				}
				$stored_files[] = array(
					'slot'          => $file['slot'],
					'stored_name'   => $name,
					'original_name' => $file['original_name'],
					'size'          => $file['size'],
					'mime'          => $file['mime'],
					'sha256'        => $file['sha256'],
					'source'        => isset( $file['source'] ) ? $file['source'] : 'uploaded',
				);
			}

			$meta = array(
				'submission_uuid' => $uuid,
				'reference'       => $reference,
				'fingerprint'     => $fingerprint,
				'job_title'       => $record['job']['title'],
				'submitted_at'    => $now_utc->format( 'Y-m-d\TH:i:s\Z' ),
				'status'          => 'pending',
			);
			$record = array_merge(
				array(
					'schema'          => 'sqf-outbox-v1',
					'form_version'    => SQF_Config::FORM_VERSION,
					'submission_uuid' => $uuid,
					'reference'       => $reference,
					'submitted_at'    => $meta['submitted_at'],
				),
				$record,
				array( 'files' => $stored_files )
			);

			$this->write_json( $staging . '/submission.json', $record );
			$this->write_json( $staging . '/meta.json', $meta );

			if ( ! @rename( $staging, $final ) ) { // phpcs:ignore -- fails if a racing request won.
				throw new SQF_Outbox_Exception( 'rename_failed' );
			}
		} catch ( Throwable $e ) {
			$this->remove_tree( $staging );
			@unlink( $this->dir . '/refs/' . $reference ); // phpcs:ignore
			$raced = $this->find( $uuid );
			if ( $raced ) {
				return $this->existing_result( $raced, $fingerprint );
			}
			throw ( $e instanceof SQF_Outbox_Exception ) ? $e : new SQF_Outbox_Exception( 'store_failed', 0, $e );
		}

		return array( 'status' => 'stored', 'meta' => $meta );
	}

	// ------------------------------------------------------------------------
	// Delivery support (used by SQF_Sender)
	// ------------------------------------------------------------------------

	/** @return string[] UUIDs of stored submissions, oldest first. */
	public function uuids() {
		$found = array();
		foreach ( glob( $this->dir . '/submissions/*', GLOB_ONLYDIR ) ?: array() as $path ) {
			$uuid = basename( $path );
			if ( SQF_Security::is_uuid4( $uuid ) ) {
				$found[ $uuid ] = (int) @filemtime( $path . '/meta.json' ); // phpcs:ignore
			}
		}
		asort( $found );
		return array_keys( $found );
	}

	/** Directory of a stored submission, or null. */
	public function submission_dir( $uuid ) {
		if ( ! SQF_Security::is_uuid4( $uuid ) || ! is_dir( $this->dir . '/submissions/' . $uuid ) ) {
			return null;
		}
		return $this->dir . '/submissions/' . $uuid;
	}

	/** Replaces meta.json atomically (write a temporary file, then rename). */
	public function update_meta( $uuid, array $meta ) {
		$dir = $this->submission_dir( $uuid );
		if ( null === $dir ) {
			throw new SQF_Outbox_Exception( 'submission_missing' );
		}
		$tmp = $dir . '/.meta-' . bin2hex( random_bytes( 6 ) ) . '.json';
		$this->write_json( $tmp, $meta );
		if ( ! @rename( $tmp, $dir . '/meta.json' ) ) { // phpcs:ignore
			@unlink( $tmp ); // phpcs:ignore
			throw new SQF_Outbox_Exception( 'write_failed' );
		}
	}

	/**
	 * Takes the delivery lock for one submission without waiting.
	 *
	 * @return resource|null Lock handle, or null if another process holds it.
	 */
	public function lock( $uuid ) {
		if ( ! SQF_Security::is_uuid4( $uuid ) ) {
			return null;
		}
		$handle = @fopen( $this->dir . '/locks/' . $uuid . '.lock', 'c' ); // phpcs:ignore
		if ( ! $handle ) {
			return null;
		}
		if ( ! flock( $handle, LOCK_EX | LOCK_NB ) ) {
			fclose( $handle );
			return null;
		}
		return $handle;
	}

	/** @param resource $handle From lock(). */
	public function unlock( $handle, $uuid ) {
		flock( $handle, LOCK_UN );
		fclose( $handle );
		if ( ! $this->submission_dir( $uuid ) ) {
			@unlink( $this->dir . '/locks/' . $uuid . '.lock' ); // phpcs:ignore
		}
	}

	/** Deletes a delivered submission, its files and its lock file; refs/ is kept. */
	public function remove_submission( $uuid ) {
		$dir = $this->submission_dir( $uuid );
		if ( null !== $dir ) {
			$this->remove_tree( $dir );
			// Safe while locked: a process that still opens the old lock file
			// finds the submission gone and stops.
			@unlink( $this->dir . '/locks/' . $uuid . '.lock' ); // phpcs:ignore
		}
	}

	// ------------------------------------------------------------------------

	private function existing_result( array $meta, $fingerprint ) {
		$same = isset( $meta['fingerprint'] ) && is_string( $meta['fingerprint'] ) && hash_equals( $meta['fingerprint'], $fingerprint );
		return array( 'status' => $same ? 'duplicate' : 'uuid_conflict', 'meta' => $same ? $meta : array() );
	}

	private function reserve_reference( $uuid, DateTimeImmutable $ist ) {
		for ( $attempt = 0; $attempt < 10; $attempt++ ) {
			$reference = SQF_Security::reference( $ist );
			$handle    = @fopen( $this->dir . '/refs/' . $reference, 'x' ); // phpcs:ignore -- 'x' fails if taken.
			if ( $handle ) {
				fwrite( $handle, $uuid );
				fclose( $handle );
				chmod( $this->dir . '/refs/' . $reference, 0600 );
				return $reference;
			}
		}
		throw new SQF_Outbox_Exception( 'reference_exhausted' );
	}

	private function ensure_dir( $path ) {
		if ( ! is_dir( $path ) && ! @mkdir( $path, 0700, true ) && ! is_dir( $path ) ) { // phpcs:ignore
			throw new SQF_Outbox_Exception( 'mkdir_failed' );
		}
		chmod( $path, 0700 );
	}

	private function write_json( $path, array $data ) {
		$json = json_encode( $data, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR );
		if ( false === file_put_contents( $path, $json . "\n", LOCK_EX ) ) {
			throw new SQF_Outbox_Exception( 'write_failed' );
		}
		chmod( $path, 0600 );
	}

	private function remove_tree( $path ) {
		if ( ! is_dir( $path ) ) {
			return;
		}
		$items = new RecursiveIteratorIterator(
			new RecursiveDirectoryIterator( $path, FilesystemIterator::SKIP_DOTS ),
			RecursiveIteratorIterator::CHILD_FIRST
		);
		foreach ( $items as $item ) {
			$item->isDir() ? rmdir( $item->getPathname() ) : unlink( $item->getPathname() );
		}
		rmdir( $path );
	}
}
