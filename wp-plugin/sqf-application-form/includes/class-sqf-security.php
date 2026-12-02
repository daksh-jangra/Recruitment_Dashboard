<?php
/**
 * Form tokens, submission UUIDs, reference numbers, client IP, and PII-free
 * logging. Pure PHP; the HMAC key is passed in.
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Security {

	const REFERENCE_ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'; // Crockford Base32.

	/** Random RFC 4122 version 4 UUID. */
	public static function uuid4() {
		$bytes    = random_bytes( 16 );
		$bytes[6] = chr( ( ord( $bytes[6] ) & 0x0F ) | 0x40 );
		$bytes[8] = chr( ( ord( $bytes[8] ) & 0x3F ) | 0x80 );
		$hex      = bin2hex( $bytes );
		return sprintf( '%s-%s-%s-%s-%s', substr( $hex, 0, 8 ), substr( $hex, 8, 4 ), substr( $hex, 12, 4 ), substr( $hex, 16, 4 ), substr( $hex, 20 ) );
	}

	public static function is_uuid4( $value ) {
		return is_string( $value ) && (bool) preg_match( '/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/', $value );
	}

	/**
	 * Signed form token "uuid.issued_at.signature". Only tokens this server
	 * issued are accepted, so the submission UUID cannot be chosen by a client.
	 */
	public static function issue_token( $key, $now, $uuid = null ) {
		$uuid    = $uuid ?: self::uuid4();
		$payload = $uuid . '.' . (int) $now;
		return $payload . '.' . hash_hmac( 'sha256', 'sqf-form-token|' . $payload, $key );
	}

	/**
	 * @return array{ok: bool, uuid?: string, reason?: string}
	 */
	public static function verify_token( $token, $key, $now, $lifetime ) {
		if ( ! is_string( $token ) || ! preg_match( '/^([0-9a-f-]{36})\.([0-9]{1,12})\.([0-9a-f]{64})$/', $token, $m ) ) {
			return array( 'ok' => false, 'reason' => 'invalid' );
		}
		list( , $uuid, $issued, $signature ) = $m;
		$expected = hash_hmac( 'sha256', 'sqf-form-token|' . $uuid . '.' . $issued, $key );
		if ( ! hash_equals( $expected, $signature ) || ! self::is_uuid4( $uuid ) ) {
			return array( 'ok' => false, 'reason' => 'invalid' );
		}
		$issued = (int) $issued;
		if ( $issued > $now + 300 || $now - $issued > $lifetime ) {
			return array( 'ok' => false, 'reason' => 'expired' );
		}
		return array( 'ok' => true, 'uuid' => $uuid );
	}

	/** SQF-YYMMDD-XXXXXX (spec section 14); date in IST, 6 random characters. */
	public static function reference( DateTimeImmutable $ist ) {
		$suffix = '';
		for ( $i = 0; $i < 6; $i++ ) {
			$suffix .= self::REFERENCE_ALPHABET[ random_int( 0, 31 ) ];
		}
		return 'SQF-' . $ist->format( 'ymd' ) . '-' . $suffix;
	}

	public static function is_reference( $value ) {
		return is_string( $value ) && (bool) preg_match( '/^SQF-[0-9]{6}-[0-9A-HJKMNP-TV-Z]{6}$/', $value );
	}

	/**
	 * The connecting IP. X-Forwarded-For is used only when the connection
	 * comes from a configured trusted proxy (spec section 12).
	 *
	 * @param array    $server  $_SERVER.
	 * @param string[] $trusted Trusted proxy IPs.
	 */
	public static function client_ip( array $server, array $trusted = array() ) {
		$remote = isset( $server['REMOTE_ADDR'] ) ? (string) $server['REMOTE_ADDR'] : '';
		if ( false === filter_var( $remote, FILTER_VALIDATE_IP ) ) {
			return null;
		}
		if ( ! in_array( $remote, $trusted, true ) || empty( $server['HTTP_X_FORWARDED_FOR'] ) ) {
			return $remote;
		}
		$hops = array_reverse( array_map( 'trim', explode( ',', (string) $server['HTTP_X_FORWARDED_FOR'] ) ) );
		foreach ( $hops as $hop ) {
			if ( false === filter_var( $hop, FILTER_VALIDATE_IP ) ) {
				return $remote;
			}
			if ( ! in_array( $hop, $trusted, true ) ) {
				return $hop;
			}
		}
		return $remote;
	}

	/**
	 * PII-free log line. Only whitelisted keys with safe values are written.
	 */
	public static function log( $event, array $context = array() ) {
		$allowed = array( 'uuid', 'reference', 'job', 'code', 'errors', 'files', 'bytes', 'attempt' );
		$parts   = array( 'event=' . preg_replace( '/[^a-z_]/', '', $event ) );
		foreach ( $context as $key => $value ) {
			if ( ! in_array( $key, $allowed, true ) ) {
				continue;
			}
			$value   = is_array( $value ) ? implode( ',', $value ) : (string) $value;
			$parts[] = $key . '=' . preg_replace( '/[^A-Za-z0-9_,.\-]/', '', $value );
		}
		error_log( '[sqf-application-form] ' . implode( ' ', $parts ) ); // phpcs:ignore
	}
}
