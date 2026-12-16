<?php
/**
 * Upload and signature validation (spec sections 9 and 10).
 *
 * Pure PHP (fileinfo + GD); no WordPress calls. File type is decided from the
 * file's content, never from the browser-supplied type, and must agree with
 * the file extension and the slot's allowed types.
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Uploads {

	const MIME_EXTENSIONS = array(
		'application/pdf' => array( 'pdf' ),
		'image/jpeg'      => array( 'jpg', 'jpeg' ),
		'image/png'       => array( 'png' ),
	);

	const MAX_IMAGE_PIXELS = 40000000; // Guards GD memory on decompression bombs.

	/** @var bool In production every file must come from is_uploaded_file(). */
	private $require_uploaded;

	/** @var array<string, string> */
	private $errors = array();

	/** @var string[] Temporary files this class created (drawn signatures). */
	private $temp_files = array();

	public function __construct( $require_uploaded = true ) {
		$this->require_uploaded = $require_uploaded;
	}

	public function __destruct() {
		$this->cleanup();
	}

	/** Removes temporary files created by this instance. */
	public function cleanup() {
		foreach ( $this->temp_files as $path ) {
			if ( is_file( $path ) ) {
				unlink( $path );
			}
		}
		$this->temp_files = array();
	}

	/**
	 * @param array      $files $_FILES.
	 * @param array      $post  Unslashed POST (for the drawn signature).
	 * @param array|null $job   Validated job, or null if the job was invalid.
	 * @param array      $proofs Proof uploads required by the rows sent
	 *                           (SQF_Validator::validate()['proofs']).
	 * @return array{errors: array<string, string>, files: array<int, array<string, mixed>>}
	 */
	public function validate( array $files, array $post, $job, array $proofs = array() ) {
		$this->errors = array();
		$accepted     = array();
		$category     = $job ? $job['category'] : '';
		$bed_ctet     = $job ? $job['bed_ctet'] : 'optional';

		foreach ( SQF_Config::document_slots() as $slot => $config ) {
			if ( ! empty( $config['teaching'] ) && 'hidden' === $bed_ctet ) {
				continue; // Not shown for this post; ignore anything sent.
			}
			$required = 'always' === $config['required']
				|| ( 'academic' === $config['required'] && 'academic' === $category )
				|| ( 'bed_ctet_required' === $config['required'] && 'required' === $bed_ctet );

			$found = 0;
			foreach ( SQF_Config::slot_inputs( $slot ) as $input ) {
				$file = $this->single_file( $files, $input );
				if ( null === $file ) {
					continue;
				}
				$checked = $this->check_file( $file, $config['label'], 'sqf-' . $input, $config['types'] );
				if ( $checked ) {
					$checked['slot'] = $slot;
					$accepted[]      = $checked;
				}
				++$found;
			}
			if ( $required && 0 === $found ) {
				$first = SQF_Config::slot_inputs( $slot )[0];
				$this->error( 'sqf-' . $first, 'Upload your ' . self::lower_first( $config['label'] ) . '.' );
			}
		}

		// One proof under each qualification and job that was filled in. Files
		// chosen under rows left empty are ignored and never sent.
		foreach ( $proofs as $proof ) {
			$id    = 'sqf-' . $proof['input'];
			$label = $proof['job']
				? 'Proof for ' . $proof['label']
				: self::upper_first( $proof['label'] ) . ' mark sheet or certificate';
			$file  = $this->single_file( $files, $proof['input'] );
			if ( null === $file ) {
				$this->error(
					$id,
					$proof['job']
						? 'Upload a proof for ' . $proof['label'] . ', for example an experience letter, offer letter, salary slip or employee ID card.'
						: 'Upload the mark sheet or certificate for ' . $proof['label'] . '.'
				);
				continue;
			}
			$checked = $this->check_file( $file, $label, $id, SQF_Config::PROOF_TYPES );
			if ( $checked ) {
				$checked['slot'] = $proof['slot'];
				$accepted[]      = $checked;
			}
		}

		$signature = $this->signature( $files, $post );
		if ( $signature ) {
			$signature['slot'] = 'signature';
			$accepted[]        = $signature;
		}

		// Totals (spec section 9): signature counts too.
		$total = 0;
		foreach ( $accepted as $file ) {
			$total += $file['size'];
		}
		if ( count( $accepted ) > SQF_Config::MAX_FILES || $total > SQF_Config::MAX_TOTAL_BYTES ) {
			$this->error( 'sqf-documents', self::total_message() );
		}

		return array(
			'errors' => $this->errors,
			'files'  => $accepted,
		);
	}

	// ------------------------------------------------------------------------

	/** Returns one $_FILES entry, or null if no file was chosen. */
	private function single_file( array $files, $input ) {
		if ( ! isset( $files[ $input ] ) || ! is_array( $files[ $input ] ) ) {
			return null;
		}
		$file = $files[ $input ];
		// Reject array-style uploads (name="x[]") for single inputs.
		foreach ( array( 'name', 'tmp_name', 'error', 'size' ) as $key ) {
			if ( ! isset( $file[ $key ] ) || is_array( $file[ $key ] ) ) {
				return null;
			}
		}
		if ( UPLOAD_ERR_NO_FILE === (int) $file['error'] ) {
			return null;
		}
		return $file;
	}

	/**
	 * @return array<string, mixed>|null
	 */
	private function check_file( array $file, $label, $id, array $allowed_types ) {
		$error = (int) $file['error'];
		if ( UPLOAD_ERR_INI_SIZE === $error || UPLOAD_ERR_FORM_SIZE === $error ) {
			$this->error( $id, "The file for {$label} is larger than 5 MB. Upload a smaller file." );
			return null;
		}
		if ( UPLOAD_ERR_PARTIAL === $error ) {
			$this->error( $id, "The file for {$label} is empty or could not be read. Upload it again." );
			return null;
		}
		if ( UPLOAD_ERR_OK !== $error ) {
			$this->error( 'sqf-form', 'We could not save your application. Nothing has been submitted. Please try again later.' );
			return null;
		}

		$path = (string) $file['tmp_name'];
		if ( $this->require_uploaded && ! is_uploaded_file( $path ) ) {
			$this->error( $id, "The file for {$label} is empty or could not be read. Upload it again." );
			return null;
		}
		return $this->check_content( $path, (string) $file['name'], $label, $id, $allowed_types );
	}

	/**
	 * Content checks shared by uploads and drawn signatures.
	 *
	 * @return array<string, mixed>|null
	 */
	private function check_content( $path, $original_name, $label, $id, array $allowed_types, $blank_check = false ) {
		clearstatcache( true, $path );
		$size = is_file( $path ) ? (int) filesize( $path ) : 0;
		if ( $size <= 0 ) {
			$this->error( $id, "The file for {$label} is empty or could not be read. Upload it again." );
			return null;
		}
		if ( $size > SQF_Config::MAX_FILE_BYTES ) {
			$this->error( $id, "The file for {$label} is larger than 5 MB. Upload a smaller file." );
			return null;
		}

		$type_message = self::type_message( $label, $allowed_types );
		$finfo        = new finfo( FILEINFO_MIME_TYPE );
		$mime         = $finfo->file( $path );
		$extension    = strtolower( pathinfo( self::clean_name( $original_name ), PATHINFO_EXTENSION ) );
		$allowed_ext  = array();
		foreach ( $allowed_types as $type ) {
			$allowed_ext = array_merge( $allowed_ext, 'jpg' === $type ? array( 'jpg', 'jpeg' ) : array( $type ) );
		}
		if (
			! is_string( $mime )
			|| ! isset( self::MIME_EXTENSIONS[ $mime ] )
			|| ! in_array( $extension, self::MIME_EXTENSIONS[ $mime ], true )
			|| ! in_array( $extension, $allowed_ext, true )
		) {
			$this->error( $id, $type_message );
			return null;
		}

		$content = file_get_contents( $path );
		if ( false === $content ) {
			$this->error( $id, "The file for {$label} is empty or could not be read. Upload it again." );
			return null;
		}

		if ( 'application/pdf' === $mime ) {
			if ( 0 !== strncmp( $content, '%PDF-', 5 ) ) {
				$this->error( $id, $type_message );
				return null;
			}
			// A complete PDF ends with "startxref" and the offset of its
			// cross-reference table (PDF 1.7, section 7.5.5; readers look in
			// the last 1024 bytes). Without it the dashboard's PDF reader
			// cannot open the file, so say so now rather than after "thank you".
			if ( false === strpos( substr( $content, -1024 ), 'startxref' ) ) {
				$this->error( $id, "The file for {$label} is empty or could not be read. Upload it again." );
				return null;
			}
			if ( self::pdf_is_damaged( $content ) ) {
				$this->error( $id, "The file for {$label} looks damaged and cannot be opened. Open it on your computer or phone, save or print it again as a PDF, and upload that." );
				return null;
			}
			if ( self::pdf_is_encrypted( $content ) ) {
				$this->error( $id, "The file for {$label} is password-protected. Upload a version without a password." );
				return null;
			}
			// The dashboard refuses PDFs with scripts, fillable XFA forms or
			// embedded media (ingest_security.inspect_pdf). Say so here, so
			// the applicant can fix it, instead of a "thank you" for an
			// application that never arrives (review 2026-12-04).
			if ( self::pdf_has_active_content( $content ) ) {
				$this->error( $id, "The file for {$label} has fillable or interactive parts. Print it to PDF (or save it as a plain PDF) and upload that." );
				return null;
			}
		} else {
			$info = @getimagesizefromstring( $content ); // phpcs:ignore -- invalid images return false.
			if ( ! $info || $info[0] < 1 || $info[1] < 1 || $info[0] * $info[1] > self::MAX_IMAGE_PIXELS ) {
				$this->error( $id, $type_message );
				return null;
			}
			// Decoding needs about 5 bytes a pixel. A very large photo (a 48 MP
			// signature photo can be under 5 MB) used to stop PHP with a fatal
			// error and lose the whole form (review 2026-12-04). Check first and
			// ask for a smaller picture instead.
			if ( ! self::fits_in_memory( (int) $info[0], (int) $info[1] ) ) {
				$this->error( $id, "The picture for {$label} is too large to check. Upload a smaller photo (for example a cropped picture or a screenshot)." );
				return null;
			}
			// The dashboard decodes every image completely and refuses damaged
			// or cut-off ones (PIL Image.load); getimagesize reads only the header.
			if ( ! self::image_decodes( $content ) ) {
				$this->error( $id, "The file for {$label} is damaged or incomplete. Upload it again, or take a new photo or scan." );
				return null;
			}
			if ( $blank_check && ! self::has_ink( $content ) ) {
				$this->error( $id, 'Add your signature.' );
				return null;
			}
		}

		return array(
			'path'          => $path,
			'original_name' => self::clean_name( $original_name ),
			'size'          => $size,
			'mime'          => $mime,
			'extension'     => 'image/jpeg' === $mime ? 'jpg' : $extension,
			'sha256'        => hash( 'sha256', $content ),
		);
	}

	/** Drawn signature (data URL) takes priority over an uploaded image. */
	private function signature( array $files, array $post ) {
		$data = ( isset( $post['sig_data'] ) && is_string( $post['sig_data'] ) ) ? trim( $post['sig_data'] ) : '';
		if ( '' !== $data ) {
			if (
				strlen( $data ) > SQF_Config::MAX_SIGNATURE_DATA
				|| ! preg_match( '#^data:image/png;base64,([A-Za-z0-9+/]+={0,2})$#', $data, $m )
			) {
				$this->error( 'sqf-signature', 'Add your signature.' );
				return null;
			}
			$binary = base64_decode( $m[1], true );
			if ( false === $binary || 0 !== strncmp( $binary, "\x89PNG\r\n\x1a\n", 8 ) ) {
				$this->error( 'sqf-signature', 'Add your signature.' );
				return null;
			}
			$path = tempnam( sys_get_temp_dir(), 'sqfsig' );
			if ( false === $path || false === file_put_contents( $path, $binary ) ) {
				$this->error( 'sqf-form', 'We could not save your application. Nothing has been submitted. Please try again later.' );
				return null;
			}
			chmod( $path, 0600 );
			$this->temp_files[] = $path;
			$checked            = $this->check_content( $path, 'signature.png', 'Your signature', 'sqf-signature', array( 'png' ), true );
			if ( $checked ) {
				$checked['source']        = 'drawn';
				$checked['original_name'] = null;
			}
			return $checked;
		}

		$file = $this->single_file( $files, 'sig_file' );
		if ( null === $file ) {
			$this->error( 'sqf-signature', 'Add your signature.' );
			return null;
		}
		$error = (int) $file['error'];
		if ( UPLOAD_ERR_OK !== $error ) {
			return $this->check_file( $file, 'Your signature', 'sqf-signature', array( 'jpg', 'png' ) );
		}
		$path = (string) $file['tmp_name'];
		if ( $this->require_uploaded && ! is_uploaded_file( $path ) ) {
			$this->error( 'sqf-signature', 'Add your signature.' );
			return null;
		}
		$checked = $this->check_content( $path, (string) $file['name'], 'Your signature', 'sqf-signature', array( 'jpg', 'png' ), true );
		if ( $checked ) {
			$checked['source'] = 'uploaded';
		}
		return $checked;
	}

	private function error( $id, $message ) {
		if ( ! isset( $this->errors[ $id ] ) ) {
			$this->errors[ $id ] = $message;
		}
	}

	// ------------------------------------------------------------------------
	// Static helpers (unit-tested directly)
	// ------------------------------------------------------------------------

	/** "Your files are too large in total…", with the limit from SQF_Config. */
	public static function total_message() {
		return 'Your files are too large in total. Upload files totalling no more than ' . (int) ( SQF_Config::MAX_TOTAL_BYTES / 1000000 ) . ' MB.';
	}

	public static function type_message( $label, array $types ) {
		$names = array_map( 'strtoupper', $types );
		if ( 1 === count( $names ) ) {
			return "The file for {$label} must be a {$names[0]} file.";
		}
		$last = array_pop( $names );
		return "The file for {$label} must be a " . implode( ', ', $names ) . " or {$last} file.";
	}

	/**
	 * TODO(verify): heuristic. Standard PDF encryption puts an /Encrypt entry
	 * in the trailer (or cross-reference stream dictionary), which is not
	 * compressed. Check against real password-protected files from common
	 * tools (Acrobat, Word "Save as PDF", phone scanner apps).
	 */
	public static function pdf_is_encrypted( $content ) {
		return (bool) preg_match( '#/Encrypt\s*(?:[0-9]+\s+[0-9]+\s+R|<<)#', $content );
	}

	/** PDF names the dashboard treats as active content (ingest_security._PDF_ACTIVE_KEYS and actions). */
	const PDF_ACTIVE_NAMES = '#/(?:JS|JavaScript|RichMedia|XFA|Launch)(?=[\s/<>\[\]()%{}]|$)#';
	/** Largest object stream inflated when looking for active content. */
	const PDF_MAX_INFLATED = 20000000;

	/**
	 * True if the PDF contains a script, an XFA (fillable) form, embedded
	 * media or a launch action: the names the dashboard looks for. Checks the
	 * PDF's own structure (text outside streams) and its compressed object
	 * streams, where modern PDFs keep most of their dictionaries. Page and
	 * image data are not searched: short names can occur there by chance.
	 * The dashboard still makes the final, full check.
	 */
	public static function pdf_has_active_content( $content ) {
		if ( preg_match( '#/JavaScript(?=[\s/<>\[\]()%{}]|$)#', $content ) ) {
			return true; // Same raw backstop as the dashboard.
		}
		$parts = self::pdf_parts( $content );
		return (bool) preg_match( self::PDF_ACTIVE_NAMES, $parts['outside'] . "\n" . $parts['objects'] );
	}

	/**
	 * True if the dashboard's PDF reader would refuse the file as damaged or
	 * as having no pages (ingest_security.inspect_pdf), 2026-12-16. That
	 * reader repairs wrong offsets, so those are allowed; it fails when a
	 * file holds no PDF objects (a renamed or garbage file), stops in the
	 * middle of a stream (cut off), or has no page. Checked here so the
	 * applicant is told now, not thanked for an application HR never gets.
	 */
	public static function pdf_is_damaged( $content ) {
		$parts = self::pdf_parts( $content );
		if ( $parts['cut_off'] ) {
			return true;
		}
		$structure = $parts['outside'] . "\n" . $parts['objects'];
		$starts    = preg_match_all( '#(?<![0-9])[0-9]+\s+[0-9]+\s+obj(?![a-zA-Z])#', $parts['outside'], $found, PREG_OFFSET_CAPTURE );
		if ( ! $starts ) {
			return true; // No PDF objects at all.
		}
		$last = end( $found[0] );
		if ( false === strpos( $parts['outside'], 'endobj', $last[1] ) ) {
			return true; // The last object never ends: the file was cut off.
		}
		if ( $parts['unread'] ) {
			return false; // Pages may be in a part not unpacked here: the dashboard decides.
		}
		if ( ! preg_match( '#/Type\s*/Page(?![a-zA-Z])#', $structure ) ) {
			return true; // No page.
		}
		// Page lists that are all empty: no page the reader can reach.
		if ( preg_match_all( '#/Kids\s*\[([^\]]*)\]#', $structure, $kids ) ) {
			return ! array_filter( $kids[1], static function ( $list ) { return '' !== trim( $list ); } );
		}
		return false;
	}

	/**
	 * The PDF split for checking: 'outside' is the text outside streams,
	 * 'objects' the inflated compressed object streams (where modern PDFs
	 * keep most dictionaries), 'cut_off' whether a stream never ends. Page
	 * and image data are left out: short names can occur there by chance.
	 *
	 * 'unread' says an object stream could not be unpacked here.
	 *
	 * @return array{outside: string, objects: string, cut_off: bool, unread: bool}
	 */
	private static function pdf_parts( $content ) {
		$outside = '';
		$objects = '';
		$cut_off = false;
		$unread  = false;
		$offset  = 0;
		$length  = strlen( $content );
		while ( $offset < $length ) {
			$start = self::stream_start( $content, $offset );
			if ( null === $start ) {
				$outside .= substr( $content, $offset );
				break;
			}
			list( $keyword, $data ) = $start;
			$end = strpos( $content, 'endstream', $data );
			if ( false === $end ) {
				$cut_off  = true;
				$outside .= substr( $content, $offset );
				break;
			}
			$dict     = substr( $content, max( $offset, $keyword - 2048 ), $keyword - max( $offset, $keyword - 2048 ) );
			$outside .= substr( $content, $offset, $keyword - $offset );
			$is_objstm = (bool) preg_match( '#/Type\s*/ObjStm#', $dict );
			if ( $is_objstm && ( ! preg_match( '#/FlateDecode#', $dict ) || preg_match( '#/DecodeParms#', $dict ) || strlen( $objects ) >= self::PDF_MAX_INFLATED ) ) {
				$unread = true;
			} elseif ( $is_objstm ) {
				$raw      = rtrim( substr( $content, $data, $end - $data ), "\r\n" );
				$inflated = @gzuncompress( $raw, self::PDF_MAX_INFLATED ); // phpcs:ignore -- false on bad data.
				if ( false === $inflated ) {
					$inflated = @gzinflate( substr( $raw, 2 ), self::PDF_MAX_INFLATED ); // phpcs:ignore
				}
				if ( is_string( $inflated ) ) {
					$objects .= $inflated . "\n";
				} else {
					$unread = true;
				}
			}
			$offset = $end + 9;
		}
		return array( 'outside' => $outside, 'objects' => $objects, 'cut_off' => $cut_off, 'unread' => $unread );
	}

	/** Next "stream" keyword at or after $offset followed by an end of line: [keyword position, data position]. */
	private static function stream_start( $content, $offset ) {
		while ( false !== ( $at = strpos( $content, 'stream', $offset ) ) ) {
			$offset = $at + 6;
			if ( $at >= 3 && 'end' === substr( $content, $at - 3, 3 ) ) {
				continue; // "endstream".
			}
			if ( "\r\n" === substr( $content, $at + 6, 2 ) ) {
				return array( $at, $at + 8 );
			}
			if ( "\n" === substr( $content, $at + 6, 1 ) || "\r" === substr( $content, $at + 6, 1 ) ) {
				return array( $at, $at + 7 );
			}
		}
		return null;
	}

	/**
	 * True if decoding a width x height image fits in PHP's memory limit, after
	 * raising it for image work. GD keeps 4 bytes a pixel plus row overhead;
	 * 5 bytes a pixel and 16 MB spare leave room for the rest of the request.
	 */
	public static function fits_in_memory( $width, $height, $limit = null ) {
		self::raise_image_memory();
		if ( null === $limit ) {
			$limit = self::to_bytes( (string) ini_get( 'memory_limit' ) );
		}
		if ( $limit <= 0 ) {
			return true; // -1: no limit.
		}
		$need = $width * $height * 5 + 16 * 1024 * 1024;
		return memory_get_usage() + $need <= $limit;
	}

	/** "256M" → bytes (PHP shorthand: K, M, G). "-1" stays -1. */
	public static function to_bytes( $value ) {
		if ( function_exists( 'wp_convert_hr_to_bytes' ) ) {
			return (int) wp_convert_hr_to_bytes( $value );
		}
		$value = strtolower( trim( $value ) );
		$bytes = (int) $value;
		$unit  = substr( $value, -1 );
		$scale = array( 'k' => 1024, 'm' => 1048576, 'g' => 1073741824 );
		return isset( $scale[ $unit ] ) ? $bytes * $scale[ $unit ] : $bytes;
	}

	/** Makes room to decode a large phone photo (up to MAX_IMAGE_PIXELS) in GD. */
	private static function raise_image_memory() {
		if ( function_exists( 'wp_raise_memory_limit' ) ) {
			wp_raise_memory_limit( 'image' ); // WordPress's own limit for image work (WP_MAX_MEMORY_LIMIT, 256 MB by default).
		}
	}

	/**
	 * True if GD can decode the whole image without complaint. GD still
	 * returns a cut-off JPEG (grey at the bottom) and only warns "Premature
	 * end of JPEG file", so any warning while decoding counts as a failure,
	 * as it does for the dashboard's reader.
	 */
	public static function image_decodes( $content ) {
		if ( 0 === strncmp( $content, "\xFF\xD8", 2 ) && ! self::jpeg_is_complete( $content ) ) {
			return false;
		}
		if ( ! function_exists( 'imagecreatefromstring' ) ) {
			return true; // TODO(verify): GD is required on the live host for this check.
		}
		self::raise_image_memory();
		$previous = ini_get( 'gd.jpeg_ignore_warning' );
		ini_set( 'gd.jpeg_ignore_warning', '0' ); // phpcs:ignore -- restored below; makes libjpeg report damage.
		$warned = false;
		set_error_handler(
			static function () use ( &$warned ) {
				$warned = true;
				return true; // Handled: nothing reaches the log or the page.
			}
		);
		try {
			$image = imagecreatefromstring( $content );
		} finally {
			restore_error_handler();
			ini_set( 'gd.jpeg_ignore_warning', false === $previous ? '1' : $previous ); // phpcs:ignore
		}
		if ( $image ) {
			imagedestroy( $image );
		}
		return $image && ! $warned;
	}

	/**
	 * True if the JPEG's segments lead all the way to its end marker (EOI).
	 * A photo cut off during upload or copying stops inside its image data.
	 * Walks the segments by their lengths, so a thumbnail inside the EXIF
	 * data does not count, and bytes after the end marker (some phones add
	 * their own) are allowed, as the dashboard's reader allows them.
	 */
	public static function jpeg_is_complete( $content ) {
		$length = strlen( $content );
		$at     = 2; // After SOI.
		while ( $at + 2 <= $length ) {
			if ( "\xFF" !== $content[ $at ] ) {
				return false;
			}
			$marker = ord( $content[ $at + 1 ] );
			if ( 0xFF === $marker ) {
				++$at; // Fill byte.
				continue;
			}
			if ( 0xD9 === $marker ) {
				return true; // EOI.
			}
			if ( 0x01 === $marker || ( $marker >= 0xD0 && $marker <= 0xD7 ) ) {
				$at += 2; // Markers without a length.
				continue;
			}
			if ( $at + 4 > $length ) {
				return false;
			}
			$segment = unpack( 'n', substr( $content, $at + 2, 2 ) )[1];
			if ( $segment < 2 ) {
				return false;
			}
			$at += 2 + $segment;
			if ( 0xDA === $marker ) {
				// Image data follows until the next marker that is not a
				// stuffed 0xFF00 or a restart marker (0xFFD0-0xFFD7).
				while ( true ) {
					$next = strpos( $content, "\xFF", $at );
					if ( false === $next || $next + 1 >= $length ) {
						return false; // Data ends before the end marker.
					}
					$byte = ord( $content[ $next + 1 ] );
					if ( 0x00 === $byte || ( $byte >= 0xD0 && $byte <= 0xD7 ) || 0xFF === $byte ) {
						$at = $next + ( 0xFF === $byte ? 1 : 2 );
						continue;
					}
					$at = $next;
					break;
				}
			}
		}
		return false;
	}

	/**
	 * True if the image has at least a few dark, opaque pixels (spec H4: the
	 * signature must not be blank). Samples about 40,000 pixels.
	 */
	public static function has_ink( $content ) {
		if ( ! function_exists( 'imagecreatefromstring' ) ) {
			return true; // TODO(verify): GD is required on the live host for this check.
		}
		self::raise_image_memory();
		$image = @imagecreatefromstring( $content ); // phpcs:ignore -- returns false on bad data.
		if ( ! $image ) {
			return false;
		}
		$width  = imagesx( $image );
		$height = imagesy( $image );
		$step   = max( 1, (int) floor( sqrt( ( $width * $height ) / 40000 ) ) );
		$ink    = 0;
		$truecolor = imageistruecolor( $image );
		for ( $y = 0; $y < $height; $y += $step ) {
			for ( $x = 0; $x < $width; $x += $step ) {
				$rgba = imagecolorat( $image, $x, $y );
				if ( $truecolor ) {
					$alpha = ( $rgba >> 24 ) & 0x7F;
					$r     = ( $rgba >> 16 ) & 0xFF;
					$g     = ( $rgba >> 8 ) & 0xFF;
					$b     = $rgba & 0xFF;
				} else {
					$c     = imagecolorsforindex( $image, $rgba );
					$alpha = $c['alpha'];
					$r     = $c['red'];
					$g     = $c['green'];
					$b     = $c['blue'];
				}
				if ( $alpha < 64 && ( 0.299 * $r + 0.587 * $g + 0.114 * $b ) < 160 ) {
					if ( ++$ink >= 20 ) {
						imagedestroy( $image );
						return true;
					}
				}
			}
		}
		imagedestroy( $image );
		return false;
	}

	/** Basename only, no control characters, at most 150 characters. */
	public static function clean_name( $name ) {
		$name = str_replace( '\\', '/', (string) $name );
		$name = basename( $name );
		$name = preg_replace( '/[\x00-\x1F\x7F]/', '', $name ) ?? '';
		if ( ! mb_check_encoding( $name, 'UTF-8' ) ) {
			$name = 'file';
		}
		return mb_substr( $name, -150, null, 'UTF-8' );
	}

	/** "additional qualification 2" → "Additional qualification 2". */
	private static function upper_first( $text ) {
		return mb_strtoupper( mb_substr( $text, 0, 1 ) ) . mb_substr( $text, 1 );
	}

	/** "Recent photograph" → "recent photograph"; "CV", "B.Ed." stay as they are. */
	private static function lower_first( $text ) {
		$second = mb_substr( $text, 1, 1 );
		if ( '' !== $second && mb_strtolower( $second ) === $second && mb_strtoupper( $second ) !== $second ) {
			return mb_strtolower( mb_substr( $text, 0, 1 ) ) . mb_substr( $text, 1 );
		}
		return $text;
	}
}
