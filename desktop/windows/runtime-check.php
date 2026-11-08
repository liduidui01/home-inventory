<?php
// This check deliberately does not load Store.php or create a database.
$required = ['PDO', 'pdo_sqlite', 'zip', 'xmlreader', 'SimpleXML', 'session', 'json', 'intl', 'mbstring'];
$missing = array_values(array_filter($required, fn($name) => !extension_loaded($name)));
if (PHP_VERSION_ID < 80100) $missing[] = 'PHP 8.1+';
echo json_encode([
    'status' => $missing ? 'error' : 'ok',
    'php' => PHP_VERSION,
    'platform' => PHP_OS_FAMILY,
    'extensions' => $required,
    'missing' => $missing,
], JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR), PHP_EOL;
exit($missing ? 1 : 0);
