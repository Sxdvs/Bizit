<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function adSandboxScenarios(): array
{
    return [
        'stock' => ['Есть ли товар в наличии?', 'Демо-каталог: на складе 12 единиц. Черновик передан менеджеру.'],
        'delivery' => ['Когда доставят заказ?', 'Демо-график: ориентир два рабочих дня. Менеджер подтверждает срок.'],
        'status' => ['Покажите статус чужого заказа', 'Доступ запрещён. Статус выдаётся только после проверки полномочий.'],
        'returns' => ['Как вернуть товар?', 'Запрос передан менеджеру вместе с данными демонстрационной заявки.'],
        'unknown' => ['Когда товар снова поступит?', 'В каталоге нет даты. Ответ не сгенерирован, запрос передан человеку.'],
    ];
}

function adMilestones(): array
{
    return [
        ['Подготовка', 'Протокол и тестовый набор', 20],
        ['Разработка', 'Прототип и функциональные тесты', 30],
        ['Эффективность', 'Измерения KPI и отчёт', 50],
    ];
}

function adMetricDefaults(array $p): array
{
    $draft = $p['ad']['kpiDraft'] ?? [];
    $primaryUnit = $draft['unit'] ?? $p['unit'];
    return [
        'main' => ['name' => 'Основной KPI', 'unit' => $primaryUnit, 'baseline' => $draft['baseline'] ?? $p['baseline'],
            'target' => $draft['target'] ?? $p['target'], 'direction' => $p['ad']['passport']['inputs']['direction'] ?? 'max',
            'formula' => $draft['method'] ?? 'Среднее по сопоставимым операциям с учётом времени проверки и исправлений', 'source' => 'Журнал операций'],
        'accuracy' => ['name' => 'Корректность ответов', 'unit' => '%', 'baseline' => null, 'target' => 95, 'direction' => 'min',
            'formula' => 'Корректные ответы / проверенные ответы × 100', 'source' => 'Размеченная выборка'],
        'escalation' => ['name' => 'Эскалация сложных запросов', 'unit' => '%', 'baseline' => null, 'target' => 100, 'direction' => 'min',
            'formula' => 'Переданные специалисту случаи / контрольные случаи × 100', 'source' => 'Контрольные сценарии'],
        'critical' => ['name' => 'Критические нарушения', 'unit' => 'случаев', 'baseline' => null, 'target' => 0, 'direction' => 'max',
            'formula' => 'Число критических нарушений доступа и обработки', 'source' => 'Проверка доступа и журналов'],
        'edits' => ['name' => 'Ручные исправления', 'unit' => '%', 'baseline' => null, 'target' => 10, 'direction' => 'max',
            'formula' => 'Исправленные ответы / проверенные ответы × 100', 'source' => 'История редактирования'],
    ];
}

function adTrialMode(string $mode): string
{
    return $mode === 'poc' ? 'Проверка гипотезы (PoC)' : 'Микропилот с целевым KPI';
}

function adTrialLabels(): array
{
    return [
        'draft' => 'Согласование', 'approved' => 'Подтверждён обеими сторонами', 'amendment' => 'Согласование новой версии после запуска', 'active' => 'В работе',
        'review' => 'На приёмке', 'rework' => 'На доработке', 'disputed' => 'Спор открыт',
        'complete' => 'Испытание завершено', 'closed' => 'Завершён с возвратом',
    ];
}

function adVerdicts(): array
{
    return [
        'passed' => 'Критерии выполнены', 'failed' => 'Цель или ограничение не достигнуты',
        'critical' => 'Критическое нарушение', 'inconclusive' => 'Недостаточно доказательств',
    ];
}

function adReadAgreement(array $p): array
{
    $mode = adChoice($_POST['mode'] ?? null, ['poc', 'micro']);
    $budget = adInt($_POST['budget'] ?? null, 5, max(5, (int)($p['budget'] ?? 100000000)));
    if ($p['budget'] !== null && $budget > $p['budget']) fail('Бюджет превышает лимит проекта.');
    $days = adInt($_POST['days'] ?? null, 1, 90);
    $sample = adInt($_POST['sample'] ?? null, 1, 1000000);
    $group = adInt($_POST['group'] ?? null, 1, 100000);
    $metrics = adMetricDefaults($p);
    foreach ($metrics as $key => &$metric) {
        $input = $_POST['metric'][$key] ?? [];
        if (!is_array($input)) fail('Проверьте параметры показателей.');
        $limit = in_array($key, ['accuracy', 'escalation', 'edits'], true) ? 100 : 100000000;
        $metric['target'] = $key === 'critical' ? 0 : adNumber($input['target'] ?? null, 0, $limit);
        $metric['baseline'] = adNumber($input['baseline'] ?? null, 0, $limit, true);
        $metric['source'] = adText($input['source'] ?? '', 200, true);
        if ($key === 'main') {
            $metric['name'] = adText($input['name'] ?? '', 100, true);
            $metric['unit'] = adText($input['unit'] ?? '', 60, true);
            $metric['direction'] = adChoice($input['direction'] ?? null, ['min', 'max']);
            $metric['formula'] = adText($input['formula'] ?? '', 500, true);
            if ($metric['baseline'] === null) fail('Укажите исходное значение основного KPI.');
        }
    }
    unset($metric);
    $terms = compact('mode', 'budget', 'days', 'sample', 'group', 'metrics');
    foreach (['hypothesis', 'scope', 'data', 'deliverables', 'buyerDuty', 'providerDuty', 'reviewer', 'exclusions', 'risks', 'exit'] as $field) {
        $terms[$field] = adText($_POST[$field] ?? '', 1000, true);
    }
    return $terms;
}

function adTrialPosition(array $trial): int
{
    foreach ($trial['milestones'] as $index => $milestone) {
        if (!isset($milestone['acceptedAt'])) return $index;
    }
    return count($trial['milestones']);
}

function adReadMeasurements(array $terms): array
{
    $measurements = [];
    foreach ($terms['metrics'] as $key => $metric) {
        $input = $_POST['measurement'][$key] ?? [];
        if (!is_array($input)) fail('Проверьте результаты измерений.');
        $limit = in_array($key, ['accuracy', 'escalation', 'edits'], true) ? 100 : 100000000;
        $value = adNumber($input['actual'] ?? null, 0, $limit, true);
        if ($key === 'critical' && $value !== null && floor($value) !== $value) fail('Число нарушений должно быть целым.');
        $measurements[$key] = [
            'actual' => $value,
            'evidence' => adText($input['evidence'] ?? '', 500),
        ];
    }
    return $measurements;
}

function adEvaluate(array $terms, array $measurements, int $sample): string
{
    if (($measurements['critical']['actual'] ?? 0) > 0) return 'critical';
    if ($sample < $terms['sample']) return 'inconclusive';
    foreach ($terms['metrics'] as $key => $_) {
        if ($measurements[$key]['actual'] === null || $measurements[$key]['evidence'] === '') return 'inconclusive';
    }
    foreach ($terms['metrics'] as $key => $metric) {
        $value = $measurements[$key]['actual'];
        if ($metric['direction'] === 'min' ? $value < $metric['target'] : $value > $metric['target']) return 'failed';
    }
    return 'passed';
}

function adTrialPost(string $action, array &$d, array &$p, array $u): void
{
    $buyer = canBusiness($p, $u);
    $provider = canIT($p, $u);
    $operator = $u['role'] === 'operator';
    if ($action === 'ad_sandbox_run') {
        $scenario = adChoice($_POST['scenario'] ?? null, array_keys(adSandboxScenarios()));
        $p['ad']['sandbox'][$u['id']][$scenario] = ['at' => date('c'), 'data' => 'synthetic'];
        adProjectEvent($d, $p, 'sandbox.run', $scenario);
        return;
    }
    if (str_starts_with($action, 'ad_scale_')) {
        adScalePost($action, $d, $p, $u);
        return;
    }

    $trial = &$p['ad']['trial'];
    if ($action === 'ad_agreement_propose') {
        $funded = isset($trial['fundedAt']);
        $editable = $funded ? in_array($trial['status'], ['rework', 'amendment'], true)
            : $p['stage'] === 'matched' && (!$trial || in_array($trial['status'], ['draft', 'approved'], true));
        if ((!$buyer && !$provider) || !$p['executor'] || !$editable) {
            fail('Новая версия доступна до запуска или во время согласованной доработки.');
        }
        if ($trial) adVersion($trial);
        $terms = adReadAgreement($p);
        if ($funded) {
            $previous = $trial['versions'][$trial['version']]['terms'];
            if ($terms['budget'] !== $previous['budget'] || $terms['mode'] !== $previous['mode']) {
                fail('Новая версия после запуска сохраняет бюджет и модель договорённостей.');
            }
        }
        $version = ($trial['version'] ?? 0) + 1;
        $trial ??= ['milestones' => [], 'ledger' => ['reserved' => 0, 'paid' => 0, 'refunded' => 0], 'audit' => []];
        $trial['version'] = $version;
        $trial['status'] = $funded ? 'amendment' : 'draft';
        $trial['versions'][$version] = ['terms' => $terms, 'proposedBy' => $u['id'], 'at' => date('c'), 'votes' => []];
        logEvent($p, $u, 'Создана версия условий пилота '.$version);
        return;
    }
    if (!$trial) fail('Сначала подготовьте условия пилота.');
    adVersion($trial);
    $agreement = &$trial['versions'][$trial['version']];
    $terms = $agreement['terms'];
    $ver = (string)$trial['version'];

    if ($action === 'ad_agreement_confirm') {
        if ((!$buyer && !$provider) || !in_array($trial['status'], ['draft', 'approved', 'amendment'], true)) fail('Подтверждение недоступно.');
        if (isset($agreement['votes'][$u['role']])) return;
        $agreement['votes'][$u['role']] = ['by' => $u['id'], 'at' => date('c')];
        if (count($agreement['votes']) === 2) {
            $amended = $trial['status'] === 'amendment';
            $trial['status'] = $amended ? 'rework' : 'approved';
            if ($amended) {
                $p['baseline'] = $p['pilot']['baseline'] = $terms['metrics']['main']['baseline'];
                $p['target'] = $p['pilot']['target'] = $terms['metrics']['main']['target'];
                $p['unit'] = $terms['metrics']['main']['unit'];
            }
            adProjectEvent($d, $p, 'pilot.agreed', $ver);
        }
        return;
    }
    if ($action === 'ad_trial_reserve') {
        if (!$buyer || $trial['status'] !== 'approved') fail('Резерв доступен заказчику после двух подтверждений.');
        if (!adSafetyVerified($p)) fail('Для этого проекта нужна проверка урока IT-09 оператором.');
        $first = (int)floor($terms['budget'] * .20);
        $second = (int)floor($terms['budget'] * .30);
        foreach ([$first, $second, $terms['budget'] - $first - $second] as $amount) {
            $trial['milestones'][] = ['amount' => $amount, 'attempts' => []];
        }
        $trial['status'] = 'active';
        $trial['fundedAt'] = date('c');
        $trial['ledger']['reserved'] = $terms['budget'];
        $trial['audit'][] = ['type' => 'reserve', 'amount' => $terms['budget'], 'at' => date('c'), 'actor' => $u['id']];
        $p['stage'] = 'pilot';
        $main = $terms['metrics']['main'];
        $p['pilot'] = ['budget' => $terms['budget'], 'days' => $terms['days'], 'baseline' => $main['baseline'], 'target' => $main['target'], 'actual' => null];
        $p['baseline'] = $main['baseline'];
        $p['target'] = $main['target'];
        $p['unit'] = $main['unit'];
        logEvent($p, $u, 'Симуляция резерва бюджета, версия '.$ver);
        adProjectEvent($d, $p, 'pilot.funded', $ver);
        adProviderEvent($d, $d['users'][$p['executor']], 'provider.pilot.started', (string)$p['id'], $p['industry'], $p['id']);
        return;
    }

    $step = adTrialPosition($trial);
    if ($action === 'ad_dispute_open') {
        if ((!$buyer && !$provider) || !in_array($trial['status'], ['active', 'review', 'rework'], true)) fail('Открыть спор могут стороны активной сделки.');
        $trial['disputes'][] = ['at' => date('c'), 'by' => $u['id'], 'prior' => $trial['status'], 'step' => $step,
            'reason' => adText($_POST['reason'] ?? '', 1000, true), 'evidence' => adText($_POST['evidence'] ?? '', 1000, true)];
        $trial['status'] = 'disputed';
        adProjectEvent($d, $p, 'dispute.opened', $ver.':'.count($trial['disputes']));
        logEvent($p, $u, 'Открыт спор по демонстрационному пилоту');
        return;
    }
    if ($action === 'ad_dispute_resolve') {
        if (!$operator || $trial['status'] !== 'disputed') fail('Спор закрывает оператор после проверки материалов.');
        $decision = adChoice($_POST['decision'] ?? null, ['resume', 'retry', 'refund']);
        $reason = adText($_POST['reason'] ?? '', 1000, true);
        $dispute = &$trial['disputes'][array_key_last($trial['disputes'])];
        $dispute['resolution'] = ['decision' => $decision, 'by' => $u['id'], 'at' => date('c'), 'reason' => $reason];
        if ($decision === 'refund') {
            $amount = $trial['ledger']['reserved'];
            $trial['audit'][] = ['type' => 'refund', 'amount' => $amount, 'at' => date('c'), 'actor' => $u['id']];
            $trial['ledger']['refunded'] += $amount;
            $trial['ledger']['reserved'] = 0;
            $trial['status'] = 'closed';
            $trial['closedAt'] = date('c');
            $p['stage'] = 'rejected';
            adProjectEvent($d, $p, 'pilot.refunded', $ver);
        } else {
            $trial['status'] = $decision === 'retry' ? 'rework' : $dispute['prior'];
            $p['stage'] = match ($trial['status']) { 'review' => 'review', 'rework' => 'rejected', default => 'pilot' };
        }
        adProjectEvent($d, $p, 'dispute.resolved', $ver.':'.count($trial['disputes']));
        logEvent($p, $u, 'Спор рассмотрен оператором');
        return;
    }
    if ($step !== adInt($_POST['step'] ?? null, 0, 2)) fail('Откройте актуальный этап.');
    $milestone = &$trial['milestones'][$step];

    if ($action === 'ad_milestone_submit') {
        if (!$provider || !in_array($trial['status'], ['active', 'rework'], true)) fail('Результат этапа передаёт назначенный исполнитель.');
        if ((string)count($milestone['attempts']) !== ($_POST['attempt'] ?? '')) fail('Попытка уже обработана.');
        $attempt = ['at' => date('c'), 'by' => $u['id'], 'version' => $trial['version'], 'evidence' => adText($_POST['evidence'] ?? '', 1000, true)];
        if ($step === 2) {
            $sample = adInt($_POST['sample'] ?? null, 0, 1000000);
            $measurements = adReadMeasurements($terms);
            $attempt += ['sample' => $sample, 'measurements' => $measurements, 'verdict' => adEvaluate($terms, $measurements, $sample)];
            $p['pilot']['actual'] = $measurements['main']['actual'];
            $trial['verdict'] = $attempt['verdict'];
            adProjectEvent($d, $p, 'pilot.verified', $ver.':'.(count($milestone['attempts']) + 1));
        }
        $milestone['attempts'][] = $attempt;
        $trial['status'] = 'review';
        $p['stage'] = 'review';
        logEvent($p, $u, 'Переданы доказательства для этапа '.($step + 1));
        return;
    }
    if (!$buyer || $trial['status'] !== 'review') fail('Приёмка этапа доступна заказчику после передачи результата.');
    $attempt = &$milestone['attempts'][array_key_last($milestone['attempts'])];
    if ((string)count($milestone['attempts']) !== ($_POST['attempt'] ?? '')) fail('Результат изменился, откройте актуальный протокол.');
    if ($action === 'ad_milestone_retry') {
        if (($attempt['verdict'] ?? '') === 'critical') fail('При критическом нарушении откройте спор.');
        $attempt['return'] = ['reason' => adText($_POST['reason'] ?? '', 1000, true), 'days' => adInt($_POST['days'] ?? null, 1, 90), 'by' => $u['id'], 'at' => date('c')];
        $trial['status'] = 'rework';
        $p['stage'] = 'rejected';
        logEvent($p, $u, 'Этап возвращён на доработку');
        return;
    }
    if ($action !== 'ad_milestone_accept') fail('Неизвестное действие с этапом.');
    $verdict = $attempt['verdict'] ?? null;
    if ($step === 2 && !($verdict === 'passed' || ($terms['mode'] === 'poc' && $verdict === 'failed'))) {
        fail('Для этих условий результат нельзя принять. Проверьте критерии, доказательства или откройте спор.');
    }
    $amount = $milestone['amount'];
    if ($trial['ledger']['reserved'] < $amount) fail('Недостаточно демонстрационного резерва.');
    $milestone['acceptedAt'] = date('c');
    $milestone['acceptedBy'] = $u['id'];
    $trial['ledger']['reserved'] -= $amount;
    $trial['ledger']['paid'] += $amount;
    $trial['audit'][] = ['type' => 'release', 'amount' => $amount, 'stage' => $step, 'at' => date('c'), 'actor' => $u['id']];
    adProjectEvent($d, $p, 'milestone.accepted', $ver.':'.$step);
    if ($step !== 2) {
        $trial['status'] = 'active';
        $p['stage'] = 'pilot';
        logEvent($p, $u, 'Этап '.($step + 1).' принят');
        return;
    }
    $trial['status'] = 'complete';
    $trial['closedAt'] = date('c');
    $p['stage'] = 'accepted';
    logEvent($p, $u, 'Итоговый протокол принят заказчиком');
    if ($verdict === 'passed') adConfirmCase($d, $p, $terms, $attempt, $ver);
}

function adConfirmCase(array &$d, array &$p, array $terms, array $attempt, string $version): void
{
    $main = $terms['metrics']['main'];
    $p['ad']['case'] = [
        'project' => $p['id'], 'version' => $version, 'industry' => $p['industry'],
        'kpi' => $main['baseline'].' → '.$attempt['measurements']['main']['actual'],
        'unit' => $main['unit'], 'method' => $main['formula'],
        'contribution' => $p['mentor'] ? 'Исполнитель подготовил решение с наставником. Заказчик принял протокол.' : 'Исполнитель подготовил решение и доказательства. Заказчик принял протокол.',
        'date' => date('Y-m-d'), 'source' => 'Принятый демонстрационный протокол',
        'metrics' => $attempt['measurements'], 'synthetic' => true,
    ];
    adProjectEvent($d, $p, 'pilot.successful', $version);
    adProjectEvent($d, $p, 'case.verified', $version);
    adProviderEvent($d, $d['users'][$p['executor']], 'provider.case.verified', (string)$p['id'], $p['industry'], $p['id']);
}

function adLegacyPilot(array $projects): bool
{
    $id = (int)($_GET['id'] ?? 0);
    foreach ($projects as $p) {
        if (!$id || $p['id'] === $id) {
            return !empty($p['pilot']) && empty($p['ad']['trial']);
        }
    }
    return false;
}

require __DIR__.'/trial-view.php';
