<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function adAgreementFields(array $p, ?array $trial): void
{
    $ret = adProjectUrl('pilot', $p);
    $old = $trial['versions'][$trial['version']]['terms'] ?? [];
    $passport = $p['ad']['passport'] ?? [];
    $sample = $p['ad']['synthetic'] ?? false;
    echo '<details class="sheet"'.($trial ? '' : ' open').'><summary>'.($trial ? 'Предложить новую версию' : 'Паспорт пилота').'</summary>';
    echo formStart('ad_agreement_propose', $ret, $p['id']);
    if ($trial) echo hid('version', $trial['version']);
    echo adOptions('Уровень испытания', 'mode', ['micro' => adTrialMode('micro'), 'poc' => adTrialMode('poc')], $old['mode'] ?? 'micro');
    echo adNumericField('Симулируемый бюджет, ₽', 'budget', $old['budget'] ?? $p['budget'], 5, max(5, (int)($p['budget'] ?? 100000000)), true, '1');
    echo adNumericField('Срок, дней', 'days', $old['days'] ?? ($sample ? 14 : null), 1, 90, true, '1');
    echo adNumericField('Минимум наблюдений', 'sample', $old['sample'] ?? ($sample ? 200 : null), 1, 1000000, true, '1');
    echo adNumericField('Человек в группе', 'group', $old['group'] ?? ($sample ? 2 : null), 1, 100000, true, '1');
    $fields = [
        'hypothesis' => ['Гипотеза', $passport['toBe'] ?? ''],
        'scope' => ['Участок и границы работы', $sample ? 'Товары и доставка. Менеджер проверяет черновики.' : ($passport['business']['process'] ?? '')],
        'data' => ['Разрешённые данные', $sample ? 'Синтетические обращения и демо-каталог.' : 'Синтетическая выборка.'],
        'deliverables' => ['Ожидаемые результаты', $sample ? 'Прототип, отчёт KPI, инструкция и расчёт внедрения.' : ''],
        'buyerDuty' => ['Обязанности заказчика', $sample ? 'Предоставить согласованную выборку и подтвердить протокол.' : ''],
        'providerDuty' => ['Обязанности исполнителя', $sample ? 'Подготовить решение, контрольные тесты и доказательства.' : ''],
        'reviewer' => ['Кто проверяет', $passport['business']['decisionMaker'] ?? ''],
        'exclusions' => ['Что исключено из работ', $sample ? 'Автоматическая отправка ответов и запись в рабочие базы.' : ''],
        'risks' => ['Риски и обязательные ограничения', implode(', ', $passport['constraints'] ?? [])],
        'exit' => ['Доработка, остановка и основание возврата', $sample ? 'Принятые этапы сохраняются. При споре остаток остаётся в резерве до решения оператора.' : ''],
    ];
    foreach ($fields as $field => [$label, $default]) echo adArea($label, $field, $old[$field] ?? $default, true);
    echo '<h3>Матрица KPI</h3>';
    foreach ($old['metrics'] ?? adMetricDefaults($p) as $key => $metric) {
        $prefix = 'metric['.$key.']';
        echo '<fieldset class="ad-options"><legend>'.e($metric['name']).'</legend>';
        if ($key === 'main') {
            echo field('Название', $prefix.'[name]', $metric['name']);
            echo field('Единица', $prefix.'[unit]', $metric['unit']);
            echo adOptions('Сравнение с целью', $prefix.'[direction]', ['max' => 'Не выше', 'min' => 'Не ниже'], $metric['direction']);
            echo adArea('Порядок измерения', $prefix.'[formula]', $metric['formula'], true);
        } else {
            echo '<p>'.e($metric['formula']).'</p>';
        }
        $max = in_array($key, ['accuracy', 'escalation', 'edits'], true) ? 100 : 100000000;
        echo adNumericField('Исходное значение', $prefix.'[baseline]', $metric['baseline'], 0, $max, $key === 'main');
        if ($key !== 'critical') echo adNumericField('Цель', $prefix.'[target]', $metric['target'], 0, $max, true);
        else echo '<p>Допустимо 0 критических нарушений.</p>';
        echo field('Источник доказательства', $prefix.'[source]', $metric['source']).'</fieldset>';
    }
    echo adSubmit('Сохранить версию условий').'</form></details>';
}

function adAgreementView(array $p, array $trial, array $u): void
{
    $v = $trial['version'];
    $ret = adProjectUrl('pilot', $p);
    $agreement = $trial['versions'][$v];
    $terms = $agreement['terms'];
    echo '<section class="sheet"><h2>Паспорт пилота, версия '.$v.'</h2>';
    echo '<p>'.e(adTrialMode($terms['mode'])).'. '.e(adTrialLabels()[$trial['status']]).'.</p>';
    echo '<dl class="ad-facts">';
    foreach (['Срок' => $terms['days'].' дн.', 'Бюджет' => money($terms['budget']),
        'Выборка' => $terms['sample'].' наблюдений, группа '.$terms['group'].' чел.',
        'Гипотеза' => $terms['hypothesis'], 'Границы' => $terms['scope'], 'Данные' => $terms['data'],
        'Результаты' => $terms['deliverables'], 'Заказчик' => $terms['buyerDuty'], 'Исполнитель' => $terms['providerDuty'],
        'Проверяющий' => $terms['reviewer'], 'Исключения' => $terms['exclusions'], 'Риски' => $terms['risks'],
        'Доработка и выход' => $terms['exit']] as $label => $value) {
        echo '<dt>'.e($label).'</dt><dd>'.e($value).'</dd>';
    }
    echo '</dl><div class="tablewrap"><table><thead><tr><th>Показатель</th><th>Исходное</th><th>Цель</th><th>Метод и источник</th></tr></thead><tbody>';
    foreach ($terms['metrics'] as $metric) {
        echo '<tr><td>'.e($metric['name']).'</td><td>'.e($metric['baseline'] ?? 'Замерить').'</td><td>'.
            e(($metric['direction'] === 'min' ? '≥ ' : '≤ ').$metric['target'].' '.$metric['unit']).'</td><td>'.
            e($metric['formula']).'<br>'.e($metric['source']).'</td></tr>';
    }
    echo '</tbody></table></div>';
    $votes = $agreement['votes'];
    echo '<p>Заказчик: '.(isset($votes['business']) ? 'подтвердил' : 'ожидается подтверждение').
        '. Исполнитель: '.(isset($votes['it']) ? 'подтвердил' : 'ожидается подтверждение').'.</p>';
    $party = canBusiness($p, $u) || canIT($p, $u);
    if (in_array($trial['status'], ['draft', 'amendment'], true) && $party && !isset($votes[$u['role']])) {
        echo actionBtn('ad_agreement_confirm', $ret, $p['id'], 'Подтвердить версию', 'gold', ['version' => $v]);
    }
    if ($trial['status'] === 'approved' && canBusiness($p, $u)) {
        if (adSafetyVerified($p)) {
            echo actionBtn('ad_trial_reserve', $ret, $p['id'], 'Имитировать резерв и запустить', 'gold', ['version' => $v]);
        } else {
            echo '<p>Исполнителю нужно пройти проверку IT-09.</p>'.linkbtn(adProjectUrl('learn', $p), 'Открыть обучение', 'ghost');
        }
    }
    if (count($trial['versions']) > 1) {
        echo '<details><summary>Предыдущие версии</summary><ul>';
        foreach ($trial['versions'] as $number => $old) {
            if ($number === $v) continue;
            $changed = array_keys(array_filter($old['terms'], fn($value, $key) => $terms[$key] !== $value, ARRAY_FILTER_USE_BOTH));
            $labels = [
                'mode' => 'формат', 'budget' => 'бюджет', 'days' => 'срок', 'sample' => 'выборка', 'group' => 'группа',
                'metrics' => 'KPI', 'hypothesis' => 'гипотеза', 'scope' => 'границы', 'data' => 'данные',
                'deliverables' => 'результаты', 'buyerDuty' => 'обязанности заказчика', 'providerDuty' => 'обязанности исполнителя',
                'reviewer' => 'проверяющий', 'exclusions' => 'исключения', 'risks' => 'риски', 'exit' => 'условия выхода',
            ];
            echo '<li>Версия '.e($number).', '.e(substr($old['at'], 0, 10)).' ('.money($old['terms']['budget']).', '.
                e($old['terms']['days']).' дн.)'.($changed ? '. Изменились: '.e(implode(', ', array_intersect_key($labels, array_flip($changed)))) : '').'</li>';
        }
        echo '</ul></details>';
    }
    echo '</section>';
}

function adMilestoneForms(array $p, array $trial, array $u): void
{
    $step = adTrialPosition($trial);
    if ($step > 2 || in_array($trial['status'], ['disputed', 'closed', 'complete'], true)) return;
    $ret = adProjectUrl('pilot', $p);
    $common = hid('version', $trial['version']).hid('step', $step);
    $milestone = $trial['milestones'][$step];
    $attempt = $milestone['attempts'] ? $milestone['attempts'][array_key_last($milestone['attempts'])] : null;
    $terms = $trial['versions'][$trial['version']]['terms'];
    if (canIT($p, $u) && in_array($trial['status'], ['active', 'rework'], true)) {
        echo '<section class="sheet"><h2>Передать результаты этапа</h2>';
        if (isset($attempt['return'])) echo '<p>Доработка за '.e($attempt['return']['days']).' дн.: '.e($attempt['return']['reason']).'</p>';
        echo formStart('ad_milestone_submit', $ret, $p['id']).$common.hid('attempt', count($milestone['attempts'])).adArea('Результат и источник доказательства', 'evidence', '', true);
        if ($step === 2) {
            echo adNumericField('Проверено наблюдений', 'sample', null, 0, 1000000, true, '1');
            foreach ($terms['metrics'] as $key => $metric) {
                $max = in_array($key, ['accuracy', 'escalation', 'edits'], true) ? 100 : 100000000;
                echo '<fieldset class="ad-options"><legend>'.e($metric['name']).'</legend>'.
                    adNumericField('Фактическое значение ('.($metric['unit'] ?: 'ед.').')', 'measurement['.$key.'][actual]', null, 0, $max, false, $key === 'critical' ? '1' : 'any').
                    field('Доказательство', 'measurement['.$key.'][evidence]', '', 'text', 'maxlength="500"').'</fieldset>';
            }
        }
        echo adSubmit('Передать на приёмку').'</form></section>';
    }
    if (canBusiness($p, $u) && $trial['status'] === 'review') {
        $extra = ['version' => $trial['version'], 'step' => $step, 'attempt' => count($milestone['attempts'])];
        $verdict = $attempt['verdict'] ?? null;
        echo '<section class="sheet"><h2>Приёмка этапа</h2>';
        if ($step !== 2 || $verdict === 'passed' || ($terms['mode'] === 'poc' && $verdict === 'failed')) {
            echo actionBtn('ad_milestone_accept', $ret, $p['id'], 'Принять этап и имитировать оплату', 'gold', $extra);
        }
        if ($verdict !== 'critical') {
            echo formStart('ad_milestone_retry', $ret, $p['id']).$common.hid('attempt', $extra['attempt']).
                adArea('Недостатки и объём доработки', 'reason', '', true).
                adNumericField('Срок доработки, дней', 'days', null, 1, 90, true, '1').adSubmit('На доработку', 'ghost').'</form>';
        }
        echo '</section>';
    }
}

function adTrialLedger(array $p, array $trial, array $u): void
{
    $ret = adProjectUrl('pilot', $p);
    $terms = $trial['versions'][$trial['version']]['terms'];
    $ledger = $trial['ledger'];
    echo '<section class="sheet"><h2>Условная сделка</h2><p class="notice">Синтетические испытания и имитация денежных операций.</p>';
    echo '<div class="stat"><div><strong>'.money($terms['budget']).'</strong><small>бюджет</small></div>'.
        '<div><strong>'.money($ledger['paid']).'</strong><small>принято и условно оплачено</small></div>'.
        '<div><strong>'.money($ledger['reserved']).'</strong><small>в резерве</small></div></div>';
    if ($ledger['refunded']) echo '<p>Условно возвращено: '.money($ledger['refunded']).'</p>';
    foreach (adMilestones() as $index => [$title, $output, $percent]) {
        $stage = $trial['milestones'][$index];
        echo '<article class="ad-stage"><h3>'.e($title).' ('.e($percent).'%)</h3><p>'.e($output).' / '.money($stage['amount']).
            (isset($stage['acceptedAt']) ? ' / Принят' : '').'</p>';
        foreach ($stage['attempts'] as $attemptIndex => $attempt) {
            echo '<details><summary>Протокол '.($attemptIndex + 1).', версия '.e($attempt['version'] ?? $trial['version']).'</summary><p>'.e($attempt['evidence']).'</p>';
            if (isset($attempt['return'])) echo '<p>Доработка: '.e($attempt['return']['reason']).', '.e($attempt['return']['days']).' дн.</p>';
            if (isset($attempt['measurements'])) {
                $metrics = $trial['versions'][$attempt['version'] ?? $trial['version']]['terms']['metrics'];
                echo '<p>'.e(adVerdicts()[$attempt['verdict']]).'. Наблюдений: '.e($attempt['sample']).'.</p><dl class="ad-facts">';
                foreach ($attempt['measurements'] as $key => $measurement) {
                    echo '<dt>'.e($metrics[$key]['name']).'</dt><dd>'.e($measurement['actual'] ?? 'Не измерен').
                        ($measurement['evidence'] === '' ? '' : ' ('.e($measurement['evidence']).')').'</dd>';
                }
                echo '</dl>';
            }
            echo '</details>';
        }
        echo '</article>';
    }
    echo '</section>';
    adMilestoneForms($p, $trial, $u);

    $party = canBusiness($p, $u) || canIT($p, $u);
    if ($party && in_array($trial['status'], ['active', 'review', 'rework'], true)) {
        echo '<details class="sheet"><summary>Открыть спор</summary>'.formStart('ad_dispute_open', $ret, $p['id']).
            hid('version', $trial['version']).adArea('Причина', 'reason', '', true).
            adArea('Доказательства', 'evidence', '', true).adSubmit('Открыть спор', 'ghost').'</form></details>';
    }
    foreach ($trial['disputes'] ?? [] as $dispute) {
        echo '<section class="sheet"><h2>Спор по этапу '.($dispute['step'] + 1).'</h2><p>'.e($dispute['reason']).'</p><p>'.e($dispute['evidence']).'</p>';
        if (isset($dispute['resolution'])) {
            echo '<p>Решение оператора: '.e($dispute['resolution']['reason']).'</p>';
        } elseif ($u['role'] === 'operator' && $trial['status'] === 'disputed') {
            echo formStart('ad_dispute_resolve', $ret, $p['id']).hid('version', $trial['version']).
                adOptions('Решение', 'decision', ['resume' => 'Возобновить этап', 'retry' => 'Доработка', 'refund' => 'Условно вернуть остаток резерва']).
                adArea('Заключение и договорное основание', 'reason', '', true).adSubmit('Сохранить решение').'</form>';
        }
        echo '</section>';
    }
}

function adTrialView(): void
{
    global $U;
    head('Песочница и пилот');
    $p = selectProject();
    if (!$p) return;
    $ret = adProjectUrl('pilot', $p);
    echo '<details class="sheet"><summary>Демо-песочница</summary><p>Пять сценариев на синтетических данных. Демо проходит без интеграций.</p>';
    foreach (adSandboxScenarios() as $id => [$question, $answer]) {
        echo '<div class="ad-stage">'.actionBtn('ad_sandbox_run', $ret, $p['id'], $question, 'ghost', ['scenario' => $id]);
        if (isset($p['ad']['sandbox'][$U['id']][$id])) echo '<p>'.e($answer).'</p>';
        echo '</div>';
    }
    echo '</details>';

    $trial = $p['ad']['trial'] ?? null;
    if (!$p['executor']) {
        echo '<section class="sheet"><p>Для согласования пилота нужна команда.</p>'.linkbtn(adProjectUrl('match', $p), 'Подбор исполнителя').'</section>';
        return;
    }
    $party = canBusiness($p, $U) || canIT($p, $U);
    if ($trial) adAgreementView($p, $trial, $U);
    if ($party && (!$trial || in_array($trial['status'], ['draft', 'approved', 'rework', 'amendment'], true))) adAgreementFields($p, $trial);
    if ($trial['fundedAt'] ?? null) adTrialLedger($p, $trial, $U);
    if (!empty($p['ad']['case'])) {
        echo '<section class="sheet"><h2>Результат пилота</h2>'.linkbtn(adProjectUrl('match', $p), 'Подтверждённый кейс и отзывы').'</section>';
        adScaleView($p, $U);
    } elseif (adReviewAvailable($p)) {
        echo '<section class="sheet">'.linkbtn(adProjectUrl('match', $p), 'Отзывы участников').'</section>';
    }
}
