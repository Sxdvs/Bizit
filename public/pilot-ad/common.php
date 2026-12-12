<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function adText(mixed $value, int $limit = 2000, bool $required = false): string
{
    if (!is_string($value) || strlen($value) > $limit * 4 || !preg_match('//u', $value)) {
        fail('Проверьте длину и формат ответа.');
    }
    $value = trim($value);
    if ($required && $value === '') fail('Заполните обязательные поля.');
    return $value;
}

function adChoice(mixed $value, array $choices): string
{
    if (!is_string($value) || !in_array($value, $choices, true)) fail('Выберите один из предложенных вариантов.');
    return $value;
}

function adNumber(mixed $value, float $min, float $max, bool $optional = false): ?float
{
    if ($optional && ($value === null || $value === '')) return null;
    $number = is_scalar($value) ? filter_var($value, FILTER_VALIDATE_FLOAT) : false;
    if ($number === false || !is_finite($number) || $number < $min || $number > $max) {
        fail('Проверьте числовые значения и допустимые диапазоны.');
    }
    return $number;
}

function adInt(mixed $value, int $min, int $max): int
{
    $number = is_scalar($value) ? filter_var($value, FILTER_VALIDATE_INT) : false;
    if ($number === false || $number < $min || $number > $max) fail('Введите целое число в указанном диапазоне.');
    return $number;
}

function adEvent(array &$d, string $type, string $subject, string $version = '1', array $context = []): void
{
    $id = $type.':'.$subject.':'.$version;
    $d['pilotAd']['events'][$id] ??= [
        'id' => $id,
        'type' => $type,
        'subject' => $subject,
        'version' => $version,
        'at' => date('c'),
        'source' => 'BizIT',
    ] + $context;
}

function adProjectEvent(array &$d, array $p, string $type, string $version = '1'): void
{
    adEvent($d, $type, $p['ad']['subject'] ?? 'project-'.$p['id'], $version, [
        'project' => $p['id'],
        'industry' => $p['industry'],
        'stage' => $p['stage'],
        'synthetic' => $p['ad']['synthetic'] ?? true,
    ]);
}

function adProviderEvent(array &$d, array $u, string $type, string $version = '1', ?string $industry = null, ?int $project = null): void
{
    adEvent($d, $type, 'provider-'.$u['id'], $version, [
        'provider' => $u['id'],
        'industry' => $industry,
        'project' => $project,
        'synthetic' => true,
    ]);
}

function adProjectUrl(string $page, array $p): string
{
    return $page.'.php?id='.$p['id'];
}

function adVersion(array $record): void
{
    if (!isset($record['version']) || (string)$record['version'] !== ($_POST['version'] ?? '')) {
        fail('Данные изменились. Откройте актуальную версию и повторите действие.');
    }
}

function adSubmit(string $label, string $style = 'gold'): string
{
    return '<button class="btn '.e($style).'" type="submit">'.e($label).'</button>';
}

function adOptions(string $label, string $name, array $values, string|int $selected = '', bool $optional = false): string
{
    $html = '<label>'.e($label).'<select name="'.e($name).'"'.($optional ? '' : ' required').'>';
    if ($optional) $html .= '<option value="">Не указано</option>';
    foreach ($values as $key => $value) {
        $html .= '<option value="'.e($key).'"'.((string)$key === (string)$selected ? ' selected' : '').'>'.e($value).'</option>';
    }
    return $html.'</select></label>';
}

function adArea(string $label, string $name, string $value = '', bool $required = false): string
{
    return '<label>'.e($label).'<textarea name="'.e($name).'" maxlength="2000"'.($required ? ' required' : '').'>'.e($value).'</textarea></label>';
}

function adNumericField(string $label, string $name, int|float|null $value, int|float $min, int|float $max, bool $required = false, string $step = 'any'): string
{
    return field($label, $name, (string)$value, 'number', ($required ? 'required ' : '').'min="'.e($min).'" max="'.e($max).'" step="'.e($step).'"');
}

function adShowFlash(): void
{
    $message = $_SESSION['flash'] ?? null;
    unset($_SESSION['flash']);
    if ($message) echo '<div class="flash'.($message['error'] ? ' error' : '').'" role="status">'.e($message['text']).'</div>';
}

function adResult(string $page, array $p, string $message): never
{
    flash($message);
    go(adProjectUrl($page, $p));
}

function adAuthReturn(string $role): string
{
    if (empty($_SESSION['pilotAdDiagnostic']['resume'])) return $role === 'business' ? 'index.php#custdev' : 'dashboard.php';
    unset($_SESSION['pilotAdDiagnostic']['resume']);
    return 'diagnosis.php#diagnostic-review';
}

require __DIR__.'/polza.php';
require __DIR__.'/diagnostic.php';
require __DIR__.'/trust.php';
require __DIR__.'/academy.php';
require __DIR__.'/trial.php';
require __DIR__.'/hub.php';
require __DIR__.'/management.php';

function adDispatch(string $action, string $page): never
{
    if ($page === 'diagnosis' && str_starts_with($action, 'ad_diag_')) adDiagnosticPost($action);

    $pages = [
        'match' => ['ad_match_select', 'ad_match_wait', 'ad_provider_save', 'ad_review', 'ad_case_share', 'ad_case_revoke', 'ad_trust_appeal', 'ad_trust_appeal_resolve'],
        'pilot' => ['ad_sandbox_run', 'ad_agreement_propose', 'ad_agreement_confirm', 'ad_trial_reserve',
            'ad_milestone_submit', 'ad_milestone_accept', 'ad_milestone_retry', 'ad_dispute_open',
            'ad_dispute_resolve', 'ad_scale_save', 'ad_scale_event'],
        'learn' => ['ad_learning_submit', 'ad_learning_review', 'ad_learning_simulate', 'ad_learning_mentor'],
        'funnel' => ['ad_intervention_save', 'ad_allocation_calculate', 'ad_target_save'],
    ];
    if (!in_array($action, $pages[$page] ?? [], true)) fail('Действие недоступно на этой странице.');

    $projectId = db(function (array &$d) use ($action, $page): ?int {
        $u = $d['users'][userId()] ?? null;
        if (!$u) fail('Войдите в личный кабинет.');
        if ($action === 'ad_provider_save') {
            adSaveProvider($d, $u);
            return null;
        }
        if ($page === 'funnel') {
            if ($action === 'ad_intervention_save') adIntervention($d, $u);
            else adManagementAction($action, $d, $u);
            return null;
        }

        $id = adInt($_POST['id'] ?? null, 1, PHP_INT_MAX);
        $p = &$d['projects'][$id];
        if (!$p || (!canSee($p, $u) && !($page === 'learn' && adIsMentor($p, $u)))) fail('Проект недоступен.');
        match ($page) {
            'match' => adTrustPost($action, $d, $p, $u),
            'learn' => adAcademyPost($action, $d, $p, $u),
            'pilot' => adTrialPost($action, $d, $p, $u),
        };
        return $id;
    });
    flash('Изменения сохранены.');
    go($page.'.php'.($projectId === null ? '' : '?id='.$projectId));
}
