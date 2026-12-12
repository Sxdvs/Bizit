<?php
declare(strict_types=1);

// The browser never supplies a portal identity or the private API address.
$page = 'chat';
require __DIR__.'/core.php';
header('Cache-Control: no-store');
header('Content-Type: application/json; charset=utf-8');
header('X-Content-Type-Options: nosniff');

function chatError(int $status, string $detail): never
{
    http_response_code($status);
    exit(json_encode(['detail' => $detail], JSON_UNESCAPED_UNICODE));
}

if (($U['role'] ?? '') !== 'business') chatError(403, 'Чат доступен только заказчику.');
if (!hash_equals($_SESSION['csrf'], $_SERVER['HTTP_X_CSRF_TOKEN'] ?? '')) {
    chatError(403, 'Сессия устарела. Обновите страницу.');
}
$port = (int)getenv('BIZIT_CHAT_PORT');
$token = getenv('BIZIT_CHAT_TOKEN');
if (!$port || !$token || !function_exists('curl_init')) {
    chatError(503, 'Для работы чата запустите портал через start.bat или chatbot/run.py.');
}

$path = $_GET['path'] ?? '';
$method = $_SERVER['REQUEST_METHOD'];
$id = '[a-f0-9-]{36}';
if (!is_string($path) || !preg_match("~^chats(?:/$id(?:/messages(?:/$id/speech)?|/attachments/(?:pdf|photo|voice)|/import)?)?$~D", $path)
    || !in_array($method, ['GET', 'POST', 'DELETE'], true)) {
    chatError(404, 'Неизвестный запрос чата.');
}
$import = str_ends_with($path, '/import');
if ($import) {
    if ($method !== 'POST') chatError(405, 'Нужен POST.');
    $path = substr($path, 0, -7).'/messages';
    $method = 'GET';
} else {
    session_write_close();
}
if (str_ends_with($path, '/speech') && isset($_GET['auto'])) $path .= '?automatic=true';
$owner = $U['chatIdentity'] ?? db(function (&$d) use ($U) {
    return $d['users'][$U['id']]['chatIdentity'] ??= bin2hex(random_bytes(32));
});
$headers = ['X-Portal-Token: '.$token, 'X-Portal-Customer: '.$owner];
$curl = curl_init("http://127.0.0.1:$port/api/$path");
if ($method === 'POST') {
    $media = str_contains($path, '/attachments/');
    $limit = $media ? 10 * 1024 * 1024 : 100000;
    $body = file_get_contents('php://input', false, null, 0, $limit + 1);
    if ($body === false || strlen($body) > $limit) chatError(413, 'Превышен размер запроса.');
    $type = $media ? explode(';', $_SERVER['CONTENT_TYPE'] ?? '')[0] : 'application/json';
    if (!preg_match('~^[a-z0-9.+-]+/[a-z0-9.+-]+$~iD', $type)) chatError(415, 'Неизвестный формат.');
    $headers[] = 'Content-Type: '.$type;
    if (($_SERVER['HTTP_X_BIZIT_MEDIA_CONSENT'] ?? '') === 'synthetic') {
        $headers[] = 'X-BizIT-Media-Consent: synthetic';
    }
    curl_setopt($curl, CURLOPT_POSTFIELDS, $body);
}
curl_setopt_array($curl, [
    CURLOPT_PROXY => '', CURLOPT_CONNECTTIMEOUT => 3, CURLOPT_TIMEOUT => 115,
    CURLOPT_HTTPHEADER => $headers, CURLOPT_CUSTOMREQUEST => $method, CURLOPT_RETURNTRANSFER => true,
    CURLOPT_HEADERFUNCTION => function ($curl, $line) {
        if (strtolower(trim($line)) === 'x-bizit-lip-sync: 1') header('X-BizIT-Lip-Sync: 1');
        return strlen($line);
    },
]);
$result = curl_exec($curl);
if ($result === false) chatError(503, 'Чат временно недоступен. Повторите попытку.');
$status = curl_getinfo($curl, CURLINFO_RESPONSE_CODE);
if ($status >= 500 && !is_array(json_decode($result, true))) chatError(502, 'Ошибка сервиса чата.');
if ($import && $status === 200) {
    require __DIR__.'/pilot-ad/chat-draft.php';
    $chat = json_decode($result, true, 64, JSON_THROW_ON_ERROR)['chat'];
    $id = chatDraftId($chat);
    $project = $D['pilotAd']['published'][$id] ?? null;
    if ($project && ($D['projects'][$project]['owner'] ?? null) === userId()) {
        flash('Интервью уже опубликовано. Для другой заявки создайте новый чат.');
        exit(json_encode(['project' => $project]));
    }
    if (isset($_SESSION['pilotAdDiagnostic']['answers']) && !isset($_GET['replace'])) {
        chatError(409, 'В диагностике уже есть черновик. Заменить его ответами из чата?');
    }
    $_SESSION['pilotAdDiagnostic'] = chatDraft($chat);
    flash('Ответы перенесены из чата. Проверьте и дополните их перед подтверждением.');
    exit('{"ok":true}');
}
$type = curl_getinfo($curl, CURLINFO_CONTENT_TYPE);
if (in_array($type, ['audio/mpeg', 'audio/wav', 'audio/ogg', 'audio/flac'], true)) header('Content-Type: '.$type);
http_response_code($status);
echo $result;
