<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    header('Content-Type: text/plain; charset=utf-8');
    echo "Not found\n";
    exit(1);
}

function fail_check(string $message, int $exitCode = 1): void
{
    fwrite(STDERR, "FAIL: {$message}\n");
    exit($exitCode);
}

function get_dashboard_domain(): string
{
    $domain = getenv('DASHBOARD_DOMAIN');
    if ($domain === false || $domain === '') {
        fail_check('Set DASHBOARD_DOMAIN to the dashboard hostname (without scheme or path).', 2);
    }

    $normalized = strtolower(rtrim($domain, '.'));
    if (
        $normalized !== $domain
        || strlen($normalized) > 253
        || strpos($normalized, '.') === false
        || filter_var($normalized, FILTER_VALIDATE_DOMAIN, FILTER_FLAG_HOSTNAME) === false
    ) {
        fail_check('DASHBOARD_DOMAIN must be a valid hostname only; URLs, paths, ports, and IP addresses are not accepted.', 2);
    }

    return $normalized;
}

function get_cron_state_paths(): array
{
    $identity = realpath(__FILE__);
    if ($identity === false) {
        fail_check('Cannot resolve this script path.');
    }

    $base = rtrim(sys_get_temp_dir(), DIRECTORY_SEPARATOR)
        . DIRECTORY_SEPARATOR
        . 'wp-connectivity-cron-'
        . hash('sha256', $identity);

    return [$base . '.json', $base . '.marker'];
}

function read_cron_state(string $statePath): ?array
{
    if (is_link($statePath) || !is_file($statePath)) {
        return null;
    }

    $contents = file_get_contents($statePath);
    if ($contents === false) {
        return null;
    }

    $state = json_decode($contents, true);
    if (!is_array($state)) {
        return null;
    }

    return $state;
}

function run_cron_probe(string $token): void
{
    if (!preg_match('/\A[a-f0-9]{48}\z/', $token)) {
        fail_check('Invalid cron probe token.', 2);
    }

    [$statePath, $markerPath] = get_cron_state_paths();
    $state = read_cron_state($statePath);
    $tokenHash = hash('sha256', $token);

    if (
        $state === null
        || !isset($state['token_hash'], $state['expires_at'])
        || !is_string($state['token_hash'])
        || !is_int($state['expires_at'])
        || $state['expires_at'] < time()
        || !hash_equals($state['token_hash'], $tokenHash)
    ) {
        fail_check('Cron probe is missing, expired, or invalid.', 2);
    }

    $marker = json_encode(
        ['token_hash' => $tokenHash, 'ran_at' => time()],
        JSON_UNESCAPED_SLASHES
    );
    if ($marker === false) {
        fail_check('Could not encode cron probe result.');
    }

    umask(0077);
    if (is_link($markerPath) || file_put_contents($markerPath, $marker, LOCK_EX) === false) {
        fail_check('Could not write the private cron probe result.');
    }
    chmod($markerPath, 0600);
    fwrite(STDOUT, "Cron probe executed.\n");
}

function valid_cron_marker(string $statePath, string $markerPath, string $domain): bool
{
    $state = read_cron_state($statePath);
    if (
        $state === null
        || !isset($state['token_hash'], $state['expires_at'], $state['domain'])
        || !is_string($state['token_hash'])
        || !is_int($state['expires_at'])
        || $state['expires_at'] < time()
        || $state['domain'] !== $domain
        || is_link($markerPath)
        || !is_file($markerPath)
    ) {
        return false;
    }

    $contents = file_get_contents($markerPath);
    if ($contents === false) {
        return false;
    }
    $marker = json_decode($contents, true);

    return is_array($marker)
        && isset($marker['token_hash'], $marker['ran_at'])
        && is_string($marker['token_hash'])
        && is_int($marker['ran_at'])
        && $marker['ran_at'] <= time()
        && $marker['ran_at'] >= time() - 300
        && hash_equals($state['token_hash'], $marker['token_hash']);
}

function test_outbound_https(string $domain): bool
{
    if (!extension_loaded('curl')) {
        fwrite(STDERR, "FAIL: PHP cURL extension is required for the HTTPS test.\n");
        return false;
    }

    $url = 'https://' . $domain . '/';
    $handle = curl_init($url);
    if ($handle === false) {
        fwrite(STDERR, "FAIL: Could not initialize the HTTPS connection test.\n");
        return false;
    }

    $configured = curl_setopt_array($handle, [
        CURLOPT_CONNECT_ONLY => true,
        CURLOPT_CONNECTTIMEOUT => 8,
        CURLOPT_TIMEOUT => 12,
        CURLOPT_SSL_VERIFYPEER => true,
        CURLOPT_SSL_VERIFYHOST => 2,
        CURLOPT_PROTOCOLS => CURLPROTO_HTTPS,
    ]);
    $connected = $configured && curl_exec($handle) !== false;
    $errorNumber = curl_errno($handle);
    curl_close($handle);

    if (!$connected) {
        fwrite(STDERR, "FAIL: HTTPS connection to {$domain} failed (cURL error {$errorNumber}).\n");
        return false;
    }

    fwrite(STDOUT, "PASS: HTTPS DNS/TLS connection established to {$domain}:443.\n");
    return true;
}

function report_php_limits(): void
{
    fwrite(STDOUT, 'upload_max_filesize=' . ini_get('upload_max_filesize') . "\n");
    fwrite(STDOUT, 'post_max_size=' . ini_get('post_max_size') . "\n");
    fwrite(STDOUT, 'max_execution_time=' . ini_get('max_execution_time') . "\n");
}

function verify_real_cron(string $domain): bool
{
    [$statePath, $markerPath] = get_cron_state_paths();
    if (valid_cron_marker($statePath, $markerPath, $domain)) {
        fwrite(STDOUT, "PASS: Real cron executed the temporary probe within the last 5 minutes.\n");
        fwrite(STDOUT, "Remove the temporary cron entry now.\n");
        return true;
    }

    $state = read_cron_state($statePath);
    if (
        $state === null
        || !isset($state['token_hash'], $state['expires_at'], $state['domain'])
        || !is_string($state['token_hash'])
        || !is_int($state['expires_at'])
        || $state['expires_at'] < time()
        || $state['domain'] !== $domain
    ) {
        try {
            $token = bin2hex(random_bytes(24));
        } catch (Throwable $error) {
            fail_check('Could not create a temporary cron challenge.');
        }

        [$statePath, $markerPath] = get_cron_state_paths();
        $stateJson = json_encode([
            'token_hash' => hash('sha256', $token),
            'expires_at' => time() + 1800,
            'domain' => $domain,
        ], JSON_UNESCAPED_SLASHES);
        if ($stateJson === false) {
            fail_check('Could not encode the temporary cron challenge.');
        }

        umask(0077);
        if (is_link($statePath) || file_put_contents($statePath, $stateJson, LOCK_EX) === false) {
            fail_check('Could not create the private temporary cron challenge.');
        }
        chmod($statePath, 0600);
        if (is_link($markerPath) || (file_exists($markerPath) && !unlink($markerPath))) {
            fail_check('Could not reset the temporary cron challenge result.');
        }
    } else {
        $token = '';
    }

    if ($token === '') {
        fwrite(STDERR, "NOT VERIFIED: The temporary cron challenge has not run yet.\n");
        $storedTokenHash = $state['token_hash'];
        fwrite(STDERR, "Wait for the current challenge to expire, then rerun this script to get a new cron command.\n");
        return false;
    }

    $command = 'DASHBOARD_DOMAIN=' . escapeshellarg($domain)
        . ' ' . escapeshellarg(PHP_BINARY)
        . ' ' . escapeshellarg(__FILE__)
        . ' --cron-probe ' . escapeshellarg($token)
        . ' >/dev/null 2>&1';

    fwrite(STDERR, "NOT VERIFIED: PHP cannot determine whether the host scheduler is active. Add this temporary line to the host's real cron scheduler:\n");
    fwrite(STDERR, "* * * * * {$command}\n");
    fwrite(STDERR, "Rerun this script after the scheduled minute; remove the temporary entry after it reports PASS. The challenge expires in 30 minutes.\n");
    return false;
}

if ($argc === 3 && $argv[1] === '--cron-probe') {
    run_cron_probe($argv[2]);
    exit(0);
}

if ($argc !== 1) {
    fail_check('Usage: DASHBOARD_DOMAIN=<hostname> php wp_connectivity_test.php', 2);
}

$dashboardDomain = get_dashboard_domain();
report_php_limits();
$httpsOk = test_outbound_https($dashboardDomain);
$cronOk = verify_real_cron($dashboardDomain);

exit($httpsOk && $cronOk ? 0 : 1);
