<?php
declare(strict_types=1);

$scriptPath = __DIR__ . '/wp_connectivity_test.php';
$failures = 0;
$tests = 0;

function assert_test(bool $condition, string $name): void
{
    global $failures, $tests;
    $tests++;
    if ($condition) {
        fwrite(STDOUT, "PASS {$name}\n");
        return;
    }

    $failures++;
    fwrite(STDERR, "FAIL {$name}\n");
}

function run_script(array $arguments, array $environment = []): array
{
    global $scriptPath;

    $command = array_merge([PHP_BINARY, $scriptPath], $arguments);
    $process = proc_open($command, [
        0 => ['pipe', 'r'],
        1 => ['pipe', 'w'],
        2 => ['pipe', 'w'],
    ], $pipes, null, $environment + $_ENV);

    if (!is_resource($process)) {
        throw new RuntimeException('Could not start PHP test process.');
    }

    fclose($pipes[0]);
    $stdout = stream_get_contents($pipes[1]);
    $stderr = stream_get_contents($pipes[2]);
    fclose($pipes[1]);
    fclose($pipes[2]);

    return [
        'status' => proc_close($process),
        'stdout' => $stdout === false ? '' : $stdout,
        'stderr' => $stderr === false ? '' : $stderr,
    ];
}

function test_web_access_is_denied(): void
{
    global $scriptPath;

    $socket = stream_socket_server('tcp://127.0.0.1:0', $errorCode, $errorMessage);
    if ($socket === false) {
        throw new RuntimeException('Could not reserve a local test port.');
    }
    $address = stream_socket_get_name($socket, false);
    fclose($socket);
    if ($address === false) {
        throw new RuntimeException('Could not determine the local test port.');
    }

    $port = (int) substr(strrchr($address, ':'), 1);
    $process = proc_open([PHP_BINARY, '-S', "127.0.0.1:{$port}", $scriptPath], [
        0 => ['file', '/dev/null', 'r'],
        1 => ['file', '/dev/null', 'a'],
        2 => ['file', '/dev/null', 'a'],
    ], $pipes);
    if (!is_resource($process)) {
        throw new RuntimeException('Could not start the local PHP test server.');
    }

    try {
        $body = false;
        $statusLine = '';
        for ($attempt = 0; $attempt < 30; $attempt++) {
            $context = stream_context_create(['http' => [
                'ignore_errors' => true,
                'timeout' => 1,
            ]]);
            $body = @file_get_contents("http://127.0.0.1:{$port}/", false, $context);
            if (function_exists('http_get_last_response_headers')) {
                $responseHeaders = http_get_last_response_headers();
            } else {
                $responseHeaders = $http_response_header ?? [];
            }
            if (isset($responseHeaders[0])) {
                $statusLine = $responseHeaders[0];
                break;
            }
            usleep(100000);
        }

        assert_test(
            is_string($body)
                && strpos($statusLine, '404') !== false
                && $body === "Not found\n"
                && strpos($body, '<?php') === false,
            'web requests receive a non-disclosing 404'
        );
    } finally {
        proc_terminate($process);
        proc_close($process);
    }
}

try {
    $missingDomain = run_script([]);
    assert_test(
        $missingDomain['status'] !== 0
            && strpos($missingDomain['stderr'], 'Set DASHBOARD_DOMAIN') !== false,
        'missing dashboard domain fails closed'
    );

    $urlInsteadOfHostname = run_script([], ['DASHBOARD_DOMAIN' => 'https://hr.example.test']);
    assert_test(
        $urlInsteadOfHostname['status'] !== 0
            && strpos($urlInsteadOfHostname['stderr'], 'valid hostname only') !== false,
        'URL input is rejected instead of permitting an arbitrary target'
    );

    $pathInDomain = run_script([], ['DASHBOARD_DOMAIN' => 'hr.example.test/path']);
    assert_test(
        $pathInDomain['status'] !== 0
            && strpos($pathInDomain['stderr'], 'valid hostname only') !== false,
        'path input is rejected'
    );

    $invalidCronToken = run_script(['--cron-probe', 'not-a-token'], [
        'DASHBOARD_DOMAIN' => 'hr.example.test',
    ]);
    assert_test(
        $invalidCronToken['status'] !== 0
            && strpos($invalidCronToken['stderr'], 'Invalid cron probe token') !== false,
        'malformed cron probe token is rejected'
    );

    $missingCronChallenge = run_script(['--cron-probe', str_repeat('a', 48)], [
        'DASHBOARD_DOMAIN' => 'hr.example.test',
    ]);
    assert_test(
        $missingCronChallenge['status'] !== 0
            && strpos($missingCronChallenge['stderr'], 'missing, expired, or invalid') !== false,
        'cron probe without a matching challenge is rejected'
    );

    test_web_access_is_denied();
} catch (Throwable $error) {
    fwrite(STDERR, 'Test harness error: ' . $error->getMessage() . "\n");
    exit(2);
}

fwrite(STDOUT, "{$tests} security checks; {$failures} failed.\n");
exit($failures === 0 ? 0 : 1);
