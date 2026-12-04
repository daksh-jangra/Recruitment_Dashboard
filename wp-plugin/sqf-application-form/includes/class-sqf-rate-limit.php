<?php
/**
 * Per-sender limit on the application form (review 2026-12-04).
 *
 * - At most RATE_LIMIT_MAX accepted applications and ATTEMPTS_MAX attempts
 *   (accepted or refused) per sender per RATE_LIMIT_WINDOW.
 * - The check and the count happen together under a database lock, so many
 *   posts sent at the same moment cannot all slip through.
 * - An accepted slot is taken before the (slow) checks and given back if the
 *   attempt is not stored.
 * - IPv6 senders are grouped by /64 (one home or office network), since each
 *   device there can have many addresses.
 *
 * @package SQF_Application_Form
 */

defined( 'ABSPATH' ) || exit;

final class SQF_Rate_Limit {

	const ATTEMPTS_MAX = 20; // Tries per hour, including refused ones.
	const LOCK_WAIT    = 5;  // Seconds to wait for another request from the same sender.

	/** The sender as counted: an IPv4 address, or an IPv6 /64 network. */
	public static function subject( $ip ) {
		$bin = @inet_pton( (string) $ip ); // phpcs:ignore -- false for bad input.
		if ( false !== $bin && 16 === strlen( $bin ) ) {
			return inet_ntop( substr( $bin, 0, 8 ) . str_repeat( "\0", 8 ) ) . '/64';
		}
		return (string) $ip;
	}

	/** Counter after one more attempt, or null if over the limit. Pure, for tests. */
	public static function next( $counter, $now ) {
		$c = self::fresh( $counter, $now );
		if ( $c['accepted'] >= SQF_Config::RATE_LIMIT_MAX || $c['attempts'] >= self::ATTEMPTS_MAX ) {
			return null;
		}
		++$c['attempts'];
		++$c['accepted']; // Reserved; given back by release() if not stored.
		return $c;
	}

	/** True if this attempt may go ahead (and is counted). */
	public static function begin( $ip, $secret, $now ) {
		$key = self::key( $ip, $secret );
		return (bool) self::locked(
			$key,
			static function () use ( $key, $now ) {
				$c = self::next( get_transient( $key ), $now );
				if ( null === $c ) {
					return false;
				}
				self::write( $key, $c, $now );
				return true;
			}
		);
	}

	/** Gives back the accepted slot of an attempt that was not stored. */
	public static function release( $ip, $secret, $now ) {
		$key = self::key( $ip, $secret );
		self::locked(
			$key,
			static function () use ( $key, $now ) {
				$c             = self::fresh( get_transient( $key ), $now );
				$c['accepted'] = max( 0, $c['accepted'] - 1 );
				self::write( $key, $c, $now );
				return true;
			}
		);
	}

	private static function fresh( $counter, $now ) {
		if ( ! is_array( $counter ) || ! isset( $counter['start'] ) || (int) $counter['start'] + SQF_Config::RATE_LIMIT_WINDOW <= $now ) {
			return array( 'start' => (int) $now, 'attempts' => 0, 'accepted' => 0 );
		}
		return array(
			'start'    => (int) $counter['start'],
			'attempts' => (int) ( $counter['attempts'] ?? 0 ),
			'accepted' => (int) ( $counter['accepted'] ?? 0 ),
		);
	}

	private static function key( $ip, $secret ) {
		return 'sqf_rl2_' . substr( hash_hmac( 'sha256', self::subject( $ip ), $secret ), 0, 32 );
	}

	private static function write( $key, array $c, $now ) {
		set_transient( $key, $c, max( 1, $c['start'] + SQF_Config::RATE_LIMIT_WINDOW - (int) $now ) );
	}

	/**
	 * Runs $work while holding a MySQL named lock (GET_LOCK / RELEASE_LOCK).
	 * If the lock cannot be had in LOCK_WAIT seconds the attempt is refused.
	 */
	private static function locked( $key, callable $work ) {
		global $wpdb;
		$got = (int) $wpdb->get_var( $wpdb->prepare( 'SELECT GET_LOCK(%s, %d)', $key, self::LOCK_WAIT ) );
		if ( 1 !== $got ) {
			return false;
		}
		try {
			return $work();
		} finally {
			$wpdb->get_var( $wpdb->prepare( 'SELECT RELEASE_LOCK(%s)', $key ) );
		}
	}
}
