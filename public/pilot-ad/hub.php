<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function adScaleEvents(): array
{
    return [
        'contract.signed' => 'Договор согласован',
        'payment.settled' => 'Оплата отмечена',
        'deployment.accepted' => 'Внедрение принято',
        'business_effect.verified' => 'Эффект измерен',
        'repeat_order.created' => 'Повторный заказ',
    ];
}

function adScaleValues(): array
{
    return [
        'hours' => ['Исходные часы в месяц', 10000000],
        'reduction' => ['Сокращение, %', 100],
        'rate' => ['Стоимость часа, ₽', 1000000],
        'realization' => ['Доля реализуемой пользы, %', 100],
        'opex' => ['Эксплуатация в месяц, ₽', 100000000],
        'capex' => ['Первоначальные затраты с пилотом, ₽', 100000000],
    ];
}

function adScaleFields(): array
{
    return [
        'scope' => 'Охват внедрения', 'integrations' => 'Интеграции и границы', 'training' => 'Обучение сотрудников',
        'support' => 'Поддержка', 'acceptance' => 'Критерии приёмки', 'verify' => 'Когда и как повторить замер',
    ];
}

function adScaleEconomy(array $v): array
{
    $saved = $v['hours'] * $v['reduction'] / 100;
    $benefit = $saved * $v['rate'] * $v['realization'] / 100;
    $net = $benefit - $v['opex'];
    return ['saved' => $saved, 'benefit' => $benefit, 'net' => $net,
        'payback' => $net > 0 ? $v['capex'] / $net : null, 'annual' => $v['capex'] + 12 * $v['opex']];
}

function adScalePost(string $action, array &$d, array &$p, array $u): void
{
    if (!canBusiness($p, $u) || empty($p['ad']['case']) || !empty($p['ad']['case']['revoked'])) fail('План внедрения доступен заказчику после успешной приёмки.');
    $scale = &$p['ad']['scale'];
    if ($action === 'ad_scale_save') {
        if (!empty($scale['events'])) fail('План уже согласован. История событий сохраняется.');
        if ($scale) adVersion($scale);
        $values = $fields = [];
        foreach (adScaleValues() as $key => [$_, $limit]) $values[$key] = adNumber($_POST[$key] ?? null, 0, $limit);
        foreach (adScaleFields() as $key => $_) $fields[$key] = adText($_POST[$key] ?? '', 1000, true);
        $version = ($scale['version'] ?? 0) + 1;
        $versions = $scale['versions'] ?? [];
        $versions[$version] = ['values' => $values, 'fields' => $fields, 'at' => date('c'), 'actor' => $u['id']];
        $scale = compact('version', 'versions') + ['events' => []];
        adProjectEvent($d, $p, 'scale.proposed', (string)$version);
        return;
    }
    if (!$scale) fail('Сначала сохраните предложение о внедрении.');
    adVersion($scale);
    $event = adChoice($_POST['event'] ?? null, array_keys(adScaleEvents()));
    if (isset($scale['events'][$event])) return;
    if ((array_keys(adScaleEvents())[count($scale['events'])] ?? null) !== $event) fail('Сначала зафиксируйте предыдущий этап.');
    $proof = adText($_POST['proof'] ?? '', 1000, true);
    $record = ['source' => $proof, 'actor' => $u['id'], 'at' => date('c'), 'synthetic' => true];
    if (in_array($event, ['contract.signed', 'payment.settled'], true)) {
        $record['amount'] = adNumber($_POST['amount'] ?? null, 0, 100000000);
    }
    if ($event === 'repeat_order.created') {
        $copy = $p;
        $copy['id'] = $d['nextProject']++;
        $copy['title'] = adText($_POST['title'] ?? '', 180, true);
        $copy['stage'] = 'new';
        $copy['date'] = date('Y-m-d');
        $copy['executor'] = $copy['pilot'] = null;
        $copy['learning'] = $copy['micro'] = $copy['history'] = $copy['tasks'] = [];
        $copy['mentor'] = false;
        $copy['ad'] = ['subject' => 'project-'.$copy['id'], 'repeatOf' => $p['id'], 'synthetic' => true];
        logEvent($copy, $u, 'Повторный заказ по проекту #'.$p['id']);
        $d['projects'][$copy['id']] = $copy;
        $record['project'] = $copy['id'];
    }
    $scale['events'][$event] = $record;
    adProjectEvent($d, $p, $event, (string)$scale['version']);
    logEvent($p, $u, 'Демонстрационное событие: '.adScaleEvents()[$event]);
}

function adScaleView(array $p, array $u): void
{
    $scale = $p['ad']['scale'] ?? null;
    $saved = $scale['versions'][$scale['version']] ?? null;
    $ret = adProjectUrl('pilot', $p);
    echo '<section class="sheet"><h2>План внедрения</h2>';
    if ($saved) {
        echo '<dl class="ad-facts">';
        foreach (adScaleFields() as $key => $label) echo '<dt>'.e($label).'</dt><dd>'.e($saved['fields'][$key]).'</dd>';
        echo '</dl>';
        $economy = adScaleEconomy($saved['values']);
        echo '<h3>Сценарная экономика</h3><dl class="ad-facts">';
        foreach ([
            'Высвобождаемое время' => round($economy['saved'], 2).' ч/мес.',
            'Оценочная польза' => money($economy['benefit']).'/мес.',
            'Польза после расходов' => money($economy['net']).'/мес.',
            'Простая окупаемость' => $economy['payback'] === null ? 'Не рассчитывается при неположительной пользе' : round($economy['payback'], 2).' мес.',
            'Стоимость владения за год' => money($economy['annual']),
        ] as $label => $value) echo '<dt>'.e($label).'</dt><dd>'.e($value).'</dd>';
        echo '</dl>';
    }
    if (canBusiness($p, $u) && empty($p['ad']['case']['revoked']) && empty($scale['events'])) {
        $passport = $p['ad']['passport'] ?? [];
        $inputs = $passport['inputs'] ?? [];
        $synthetic = $p['ad']['synthetic'] ?? false;
        $defaults = ['hours' => $passport['estimates']['hours'] ?? null, 'reduction' => $inputs['reduction'] ?? null,
            'rate' => $inputs['hourRate'] ?? null, 'realization' => $synthetic ? 80 : null,
            'opex' => $synthetic ? 20000 : null, 'capex' => $synthetic ? 150000 : null];
        $description = $synthetic ? [
            'scope' => 'Все 5 менеджеров и согласованные сценарии обработки обращений.',
            'integrations' => '1С, Битрикс24 и таблицы после проверки доступов.',
            'training' => 'Проверка черновиков и передача исключений сотруднику.',
            'support' => 'Контроль качества ответов и журналов на согласованном окне.',
            'acceptance' => 'Повторить методику пилота на рабочей группе и сохранить обязательные ограничения.',
            'verify' => 'После запуска провести повторный замер на сопоставимых обращениях.',
        ] : [];
        echo '<details'.($saved ? '' : ' open').'><summary>'.($saved ? 'Уточнить предложение' : 'Подготовить предложение').'</summary>';
        echo formStart('ad_scale_save', $ret, $p['id']);
        if ($saved) echo hid('version', $scale['version']);
        foreach (adScaleFields() as $key => $label) echo adArea($label, $key, $saved['fields'][$key] ?? $description[$key] ?? '', true);
        foreach (adScaleValues() as $key => [$label, $limit]) {
            echo adNumericField($label, $key, $saved['values'][$key] ?? $defaults[$key] ?? null, 0, $limit, true);
        }
        echo adSubmit('Сохранить предложение').'</form></details>';
    }

    if ($scale) {
        $labels = adScaleEvents();
        echo '<h3>События внедрения</h3><p class="muted">Демонстрационные записи.</p><ol>';
        foreach ($scale['events'] as $event => $record) {
            echo '<li>'.e($labels[$event]).': '.e($record['source']);
            if (isset($record['amount'])) echo ' ('.money($record['amount']).')';
            if (isset($record['project'])) echo ' '.linkbtn(projectLink($record['project']), 'Проект', 'ghost');
            echo '</li>';
        }
        echo '</ol>';
        $next = array_keys($labels)[count($scale['events'])] ?? null;
        if ($next && canBusiness($p, $u) && empty($p['ad']['case']['revoked'])) {
            echo formStart('ad_scale_event', $ret, $p['id']).hid('version', $scale['version']).hid('event', $next);
            echo adArea('Основание или доказательство', 'proof', '', true);
            if (in_array($next, ['contract.signed', 'payment.settled'], true)) echo adNumericField('Сумма, ₽', 'amount', null, 0, 100000000, true);
            if ($next === 'repeat_order.created') echo field('Название новой задачи', 'title');
            echo adSubmit($labels[$next], 'ghost').'</form>';
        }
    }
    echo '</section>';
}

function adFunnelDefinition(): array
{
    return [
        'Бизнес' => [
            'diagnostic.started' => 'Начали диагностику', 'diagnostic.completed' => 'Подтвердили описание',
            'project.confirmed' => 'Опубликовали задачу', 'team.selected' => 'Выбрали команду',
            'pilot.funded' => 'Запустили пилот', 'pilot.successful' => 'Успешно приняли пилот',
            'contract.signed' => 'Согласовали коммерческий заказ', 'payment.settled' => 'Отметили оплату',
            'deployment.accepted' => 'Приняли внедрение', 'business_effect.verified' => 'Подтвердили эффект',
            'repeat_order.created' => 'Создали повторный заказ',
        ],
        'Исполнители' => [
            'provider.profiled' => 'Указали профиль', 'provider.available' => 'Открыли доступность',
            'provider.matched' => 'Подобраны к задаче', 'provider.pilot.started' => 'Участвовали в пилоте',
            'provider.case.verified' => 'Получили подтверждённый кейс',
        ],
    ];
}

function adReportFilter(): array
{
    $pick = static fn(string $key): string => is_string($_GET[$key] ?? null) ? $_GET[$key] : '';
    $date = static fn(string $s): string => preg_match('/^\d{4}-\d{2}-\d{2}$/D', $s) ? $s : '';
    $industry = $pick('industry');
    $cohort = $pick('cohort');
    $stage = $pick('stage');
    return [
        'industry' => in_array($industry, adIndustries(), true) ? $industry : '',
        'from' => $date($pick('from')), 'to' => $date($pick('to')),
        'cohort' => preg_match('/^\d{4}-\d{2}$/D', $cohort) ? $cohort : '',
        'stage' => in_array($stage, ['new','matched','pilot','review','accepted','rejected'], true) ? $stage : '',
    ];
}

function adFilteredEvents(array $d, array $projects, array $u, array $filter): array
{
    $operator = $u['role'] === 'operator';
    $bySubject = $byId = [];
    foreach ($projects as $p) {
        $bySubject[$p['ad']['subject'] ?? 'project-'.$p['id']] = $p;
        $byId[$p['id']] = $p;
    }
    $events = array_values($d['pilotAd']['events'] ?? []);
    $starts = $industries = [];
    foreach ($events as $event) {
        $key = $event['subject'];
        $starts[$key] ??= substr($event['at'], 0, 7);
        if (!empty($event['industry'])) $industries[$key] = $event['industry'];
    }
    return array_values(array_filter($events, static function (array $event) use ($bySubject, $byId, $u, $operator, $filter, $starts, $industries): bool {
        $key = $event['subject'];
        $p = $bySubject[$key] ?? $byId[$event['project'] ?? 0] ?? null;
        if (!$operator && !$p && ($event['provider'] ?? null) !== $u['id']) return false;
        $industry = $p['industry'] ?? $event['industry'] ?? $industries[$key] ?? '';
        if ($filter['industry'] !== '' && $industry !== $filter['industry']) return false;
        if ($filter['stage'] !== '' && ($p['stage'] ?? null) !== $filter['stage']) return false;
        if ($filter['cohort'] !== '' && $starts[$key] !== $filter['cohort']) return false;
        $date = substr($event['at'], 0, 10);
        return ($filter['from'] === '' || $date >= $filter['from']) && ($filter['to'] === '' || $date <= $filter['to']);
    }));
}

function adFunnelRows(array $events, array $stages): array
{
    $visits = [];
    foreach ($events as $event) $visits[$event['type']][$event['subject']] = true;
    $result = [];
    $previous = null;
    foreach ($stages as $event => $name) {
        $subjects = $visits[$event] ?? [];
        $count = count($subjects);
        $converted = $previous === null || !$previous ? null : count(array_intersect_key($subjects, $previous)) / count($previous);
        $result[] = ['name' => $name, 'count' => $count, 'rate' => $converted, 'event' => $event, 'previous' => count($previous ?? [])];
        $previous = $subjects;
    }
    return $result;
}

function adBottleneck(array $rows): ?array
{
    $lowest = null;
    foreach ($rows as $row) {
        if ($row['rate'] === null || ($lowest && $lowest['rate'] <= $row['rate'])) continue;
        $lowest = $row;
    }
    return $lowest;
}

function adBottleneckAction(string $event): string
{
    return [
        'diagnostic.completed' => 'Проверить, на каком вопросе участники прерывают анкету.',
        'project.confirmed' => 'Проверить качество паспорта и предложить помощь с уточнением задачи.',
        'team.selected' => 'Проверить покрытие и привлечь отраслевых исполнителей.',
        'pilot.funded' => 'Проверить бюджет, условия пилота и причины отказов.',
        'pilot.successful' => 'Проверить критерии, доказательства и необходимость наставничества.',
        'contract.signed' => 'Обсудить обоснование внедрения и порядок согласования с ЛПР.',
        'repeat_order.created' => 'Уточнить подтверждённую пользу и сложности сопровождения.',
    ][$event] ?? 'Изучить незавершённые проекты и проверить причины перехода.';
}

function adEconomy(): array
{
    $defs = [
        'deals' => ['Сделок за месяц', 80, 1000000], 'check' => ['Средний оборот сделки, ₽', 100000, 100000000],
        'fee' => ['Комиссия, %', 10, 100], 'variable' => ['Переменные расходы на сделку, ₽', 3000, 100000000],
        'newClients' => ['Новых платящих клиентов', 20, 1000000], 'cac' => ['CAC, ₽ на клиента', 5000, 100000000],
        'fixed' => ['Постоянные расходы, ₽', 300000, 100000000],
    ];
    $v = [];
    foreach ($defs as $key => [$label, $default, $max]) {
        $raw = is_scalar($_GET[$key] ?? null) ? filter_var($_GET[$key], FILTER_VALIDATE_FLOAT) : false;
        $v[$key] = $raw === false || !is_finite($raw) ? $default : max(0, min($max, $raw));
    }
    $gmv = $v['deals'] * $v['check'];
    $revenue = $gmv * $v['fee'] / 100;
    $cm = $v['check'] * $v['fee'] / 100 - $v['variable'];
    $acquisition = $v['newClients'] * $v['cac'];
    $profit = $revenue - $v['deals'] * $v['variable'] - $acquisition - $v['fixed'];
    $breakEven = $cm > 0 ? ceil(($acquisition + $v['fixed']) / $cm) : null;
    return compact('defs', 'v', 'gmv', 'revenue', 'cm', 'acquisition', 'profit', 'breakEven');
}

function adIntervention(array &$d, array $u): void
{
    if ($u['role'] !== 'operator') fail('Вмешательства фиксирует оператор.');
    $types = array_keys(adFunnelDefinition()['Бизнес'] + adFunnelDefinition()['Исполнители']);
    $stage = adChoice($_POST['stage'] ?? null, $types);
    $hypothesis = adText($_POST['hypothesis'] ?? '', 1000, true);
    $owner = adText($_POST['owner'] ?? '', 150, true);
    $check = adText($_POST['check'] ?? '', 1000, true);
    $cost = adNumber($_POST['cost'] ?? null, 0, 100000000);
    $id = hash('sha256', json_encode([$stage, $hypothesis, $owner, $check, $cost, $u['id']], JSON_THROW_ON_ERROR));
    $d['pilotAd']['interventions'][$id] ??= compact('stage', 'hypothesis', 'owner', 'check', 'cost') + ['at' => date('c'), 'by' => $u['id']];
}

function adHubView(): void
{
    global $U, $D, $P;
    head('Воронка и коммерциализация');
    $filters = adReportFilter();
    $events = adFilteredEvents($D, $P, $U, $filters);
    $definitions = adFunnelDefinition();
    echo '<section class="sheet"><h2>События за период</h2><form method="get" class="fields">';
    $industries = adIndustries();
    $stages = ['new','matched','pilot','review','accepted','rejected'];
    echo adOptions('Отрасль', 'industry', array_combine($industries, $industries), $filters['industry'], true).
        field('Когорта (месяц входа)', 'cohort', $filters['cohort'], 'month', '').
        field('С даты', 'from', $filters['from'], 'date', '').field('По дату', 'to', $filters['to'], 'date', '').
        adOptions('Состояние проекта', 'stage', array_combine($stages, array_map('stageName', $stages)), $filters['stage'], true).
        adSubmit('Применить фильтры').'</form></section>';
    $bottleneck = null;
    echo '<div class="twocol">';
    foreach ($definitions as $label => $stages) {
        $rows = adFunnelRows($events, $stages);
        if ($label === 'Бизнес') $bottleneck = adBottleneck($rows);
        echo '<section class="sheet"><h2>'.e($label).'</h2><div class="tablewrap"><table><thead><tr><th>Этап</th><th>Участники или задачи</th><th>Переход</th></tr></thead><tbody>';
        foreach ($rows as $row) {
            echo '<tr><td>'.e($row['name']).'</td><td>'.e($row['count']).'</td><td>'.e($row['rate'] === null ? 'Нет базы' : round($row['rate'] * 100, 1).'%').'</td></tr>';
        }
        echo '</tbody></table></div></section>';
    }
    echo '</div>';
    if ($bottleneck) {
        echo '<section class="sheet"><h2>Слабый переход</h2><p>'.e($bottleneck['name']).', '.e(round($bottleneck['rate'] * 100, 1)).'%.</p>';
        echo '<p>'.e(adBottleneckAction($bottleneck['event'])).'</p></section>';
    }

    if ($U['role'] === 'operator') {
        $eligible = array_filter($P, fn($p) => isset($p['ad']['passport']) &&
            ($filters['industry'] === '' || $p['industry'] === $filters['industry']));
        $candidateCounts = [];
        $covered = 0;
        foreach ($eligible as $p) {
            $candidates = adCandidates($D, $p);
            if ($candidates) $covered++;
            foreach ($candidates as $candidate) {
                $id = $candidate['user']['id'];
                $candidateCounts[$id] = ($candidateCounts[$id] ?? 0) + 1;
            }
        }
        echo '<section class="sheet"><h2>Покрытие задач</h2><p>'.($eligible ? $covered.' из '.count($eligible).' задач с доступными командами' : 'Пока нет подтверждённых задач в сегменте').'.</p></section>';
        adProviderCapacityView($D, $candidateCounts, $filters['industry']);
        adManagementView($D, $eligible);
        adCohortView($P, $filters);
        adReferenceFunnelView();
        adOperatorReviewQueue($P);
        echo '<details class="sheet"><summary>Управленческое действие</summary>'.formStart('ad_intervention_save', 'funnel.php').
            adOptions('Этап', 'stage', $definitions['Бизнес'] + $definitions['Исполнители'], $bottleneck['event'] ?? '').
            adArea('Гипотеза и действие', 'hypothesis', '', true).field('Ответственный', 'owner').
            adArea('Как проверить результат', 'check', '', true).adNumericField('Стоимость, ₽', 'cost', null, 0, 100000000, true).
            adSubmit('Сохранить действие').'</form>';
        foreach (array_slice(array_reverse($D['pilotAd']['interventions'] ?? []), 0, 10) as $entry) {
            echo '<p><b>'.e($entry['owner']).'</b>: '.e($entry['hypothesis']).'. '.e($entry['check']).' ('.money($entry['cost']).')</p>';
        }
        echo '</details>';
    }
    echo '<details class="sheet"><summary>Журнал событий</summary><div class="tablewrap"><table><thead><tr><th>Дата</th><th>Событие</th><th>Проект</th><th>Источник</th></tr></thead><tbody>';
    foreach (array_slice(array_reverse($events), 0, 100) as $event) {
        echo '<tr><td>'.e(substr($event['at'], 0, 16)).'</td><td>'.e($event['type']).'</td><td>'.e($event['project'] ?? '').'</td><td>'.
            e($event['source']).(!empty($event['synthetic']) ? ' (демо)' : '').'</td></tr>';
    }
    if (!$events) echo '<tr><td colspan="4">Событий пока нет.</td></tr>';
    echo '</tbody></table></div></details>';

    $economy = adEconomy();
    echo '<section class="sheet"><h2>Сценарная экономика</h2><form method="get" class="fields">';
    foreach ($filters as $key => $value) echo hid($key, $value);
    foreach ($economy['defs'] as $key => [$label, $default, $max]) {
        echo adNumericField($label, $key, $economy['v'][$key], 0, $max, true, in_array($key, ['deals', 'newClients'], true) ? '1' : 'any');
    }
    echo adSubmit('Пересчитать').'</form><dl class="ad-facts">';
    foreach ([
        'Оборот' => money($economy['gmv']), 'Доход от комиссии' => money($economy['revenue']),
        'Вклад сделки до CAC' => money($economy['cm']), 'Затраты на привлечение' => money($economy['acquisition']),
        'Операционный результат' => money($economy['profit']), 'Сделок для безубыточности' => $economy['breakEven'] ?? 'Нет при таком вкладе сделки',
    ] as $name => $value) echo '<dt>'.e($name).'</dt><dd>'.e($value).'</dd>';
    echo '</dl></section>';
}

function adProviderCapacityView(array $d, array $candidateCounts, string $industry): void
{
    echo '<details class="sheet"><summary>Загрузка исполнителей</summary><div class="tablewrap"><table><thead>'.
        '<tr><th>Команда</th><th>Свободные слоты</th><th>Заявленные часы</th><th>Подходящие задачи</th></tr></thead><tbody>';
    foreach ($d['users'] as $u) {
        if ($u['role'] !== 'it') continue;
        $profile = adProvider($u);
        if ($industry !== '' && !in_array($industry, $profile['industries'], true)) continue;
        $engaged = count(array_filter($d['projects'], fn($p) => $p['executor'] === $u['id'] &&
            in_array($p['stage'], ['matched', 'pilot', 'review', 'rejected'], true) &&
            ($p['ad']['trial']['status'] ?? '') !== 'closed'));
        $fits = $candidateCounts[$u['id']] ?? 0;
        echo '<tr><td>'.e($u['company']).'</td><td>'.e(max(0, $profile['slots'] - $engaged)).'</td><td>'.
            e($profile['hours']).'</td><td>'.e($fits).'</td></tr>';
    }
    echo '</tbody></table></div></details>';
}

function adCohortView(array $projects, array $filters): void
{
    $payments = $first = [];
    foreach ($projects as $p) {
        $paid = $p['ad']['scale']['events']['payment.settled'] ?? null;
        if (!$paid) continue;
        $buyer = $p['owner'];
        $first[$buyer] ??= ['at' => $paid['at'], 'project' => $p['id']];
        if ($paid['at'] < $first[$buyer]['at'] || ($paid['at'] === $first[$buyer]['at'] && $p['id'] < $first[$buyer]['project'])) {
            $first[$buyer] = ['at' => $paid['at'], 'project' => $p['id']];
        }
        $payments[] = ['owner' => $buyer, 'project' => $p['id'], 'industry' => $p['industry'], 'stage' => $p['stage']] + $paid;
    }
    $cohorts = [];
    foreach ($payments as $paid) {
        $month = substr($first[$paid['owner']]['at'], 0, 7);
        $date = substr($paid['at'], 0, 10);
        if (($filters['industry'] !== '' && $paid['industry'] !== $filters['industry']) ||
            ($filters['stage'] !== '' && $paid['stage'] !== $filters['stage']) ||
            ($filters['cohort'] !== '' && $month !== $filters['cohort']) ||
            ($filters['from'] !== '' && $date < $filters['from']) || ($filters['to'] !== '' && $date > $filters['to'])) continue;
        if (strtotime($paid['at']) - strtotime($first[$paid['owner']]['at']) > 90 * 86400) continue;
        $cohorts[$month] ??= ['buyers' => [], 'orders' => 0, 'amount' => 0.0, 'repeat' => 0];
        $cohorts[$month]['buyers'][$paid['owner']] = true;
        $cohorts[$month]['orders']++;
        $cohorts[$month]['amount'] += $paid['amount'];
        if ($paid['project'] !== $first[$paid['owner']]['project']) $cohorts[$month]['repeat']++;
    }
    echo '<details class="sheet"><summary>Когорты по первой условной оплате</summary><p>Окно 90 дней от первой оплаты каждого заказчика.</p>';
    echo '<div class="tablewrap"><table><thead><tr><th>Месяц</th><th>Заказчики</th><th>Заказы</th><th>Повторные оплаты</th><th>Условный оборот</th></tr></thead><tbody>';
    ksort($cohorts);
    foreach ($cohorts as $month => $c) {
        echo '<tr><td>'.e($month).'</td><td>'.count($c['buyers']).'</td><td>'.e($c['orders']).'</td><td>'.e($c['repeat']).'</td><td>'.money($c['amount']).'</td></tr>';
    }
    if (!$cohorts) echo '<tr><td colspan="5">Нет условных оплат в выбранном периоде.</td></tr>';
    echo '</tbody></table></div></details>';
}

function adReferenceFunnelView(): void
{
    $rows = [
        ['Привлечены', 40, 30, 30], ['Диагностика', 32, 24, 18], ['Подтверждена задача', 28, 18, 14],
        ['Найдена команда', 21, 12, 7], ['Запущен пилот', 17, 9, 4], ['Пилот успешен', 12, 6, 3], ['Коммерческий заказ', 8, 4, 2],
    ];
    echo '<details class="sheet"><summary>Пример отраслевой когорты из спецификации</summary>';
    echo '<div class="tablewrap"><table><thead><tr><th>Этап</th><th>Retail</th><th>Industrial</th><th>Agri</th><th>Всего</th><th>Переход</th></tr></thead><tbody>';
    $previous = null;
    foreach ($rows as [$stage, $retail, $industrial, $agri]) {
        $total = $retail + $industrial + $agri;
        echo '<tr><td>'.e($stage).'</td><td>'.$retail.'</td><td>'.$industrial.'</td><td>'.$agri.'</td><td>'.$total.'</td><td>'.
            ($previous ? round(100 * $total / $previous, 1).'%' : '').'</td></tr>';
        $previous = $total;
    }
    echo '</tbody></table></div><p>Сквозная конверсия 14%. Значения условные.</p></details>';
}

function adOperatorReviewQueue(array $projects): void
{
    $open = array_filter($projects, static function (array $p): bool {
        if (($p['ad']['trial']['status'] ?? '') === 'disputed') return true;
        foreach ($p['ad']['appeals'] ?? [] as $appeal) if (!isset($appeal['resolution'])) return true;
        return false;
    });
    if (!$open) return;
    echo '<section class="sheet"><h2>Проверка споров и апелляций</h2><ul>';
    foreach ($open as $p) {
        $target = ($p['ad']['trial']['status'] ?? '') === 'disputed' ? 'pilot' : 'match';
        echo '<li><a href="'.e(adProjectUrl($target, $p)).'">'.e($p['title']).'</a></li>';
    }
    echo '</ul></section>';
}
