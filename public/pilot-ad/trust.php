<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function adProvider(array $u): array
{
    $demo = [
        'it@bizit.demo' => ['Розничная торговля', 'Логистика', 'Услуги'],
        'data@bizit.demo' => ['Производство', 'Финансы', 'Образование'],
        'mentor@bizit.demo' => ['Розничная торговля', 'Услуги', 'Образование'],
    ];
    $industries = $demo[$u['email']] ?? [];
    return $u['ad']['provider'] ?? [
        'industries' => $industries, 'slots' => $industries ? 2 : 0, 'hours' => $industries ? 80 : 0,
        'budget' => null, 'mentor' => $u['email'] === 'mentor@bizit.demo', 'declared' => (bool)$industries,
    ];
}

function adSaveProvider(array &$d, array $u): void
{
    if ($u['role'] !== 'it') fail('Профиль исполнителя доступен исполнителю.');
    $industries = $_POST['industries'] ?? [];
    if (!is_array($industries)) fail('Выберите отрасли из списка.');
    $industries = array_values(array_unique(array_map(fn($v) => adChoice($v, adIndustries()), $industries)));
    $profile = [
        'industries' => $industries,
        'slots' => adInt($_POST['slots'] ?? null, 0, 100),
        'hours' => adInt($_POST['hours'] ?? null, 0, 2000),
        'budget' => adNumber($_POST['budget'] ?? null, 1, 100000000, true),
        'mentor' => ($_POST['mentor'] ?? '') === 'yes',
        'declared' => true,
    ];
    if ($profile['slots'] > 0 && ($profile['hours'] === 0 || !$industries)) {
        fail('Для подбора укажите отрасли и доступные часы.');
    }
    $previous = adProvider($u);
    $d['users'][$u['id']]['ad']['provider'] = $profile;
    adProviderEvent($d, $u, 'provider.profiled', '1', $industries[0] ?? null);
    if ($profile['slots'] > 0 && $profile['hours'] > 0) {
        adProviderEvent($d, $u, 'provider.available', '1', $industries[0] ?? null);
    }
    if ($previous['slots'] > 0 && $profile['slots'] === 0) {
        adProviderEvent($d, $u, 'provider.unavailable', (string)count($d['pilotAd']['events'] ?? []));
    }
}

function adReviewFields(string $role): array
{
    return $role === 'business'
        ? ['task' => 'Понимание задачи', 'communication' => 'Понятность коммуникации',
            'commitments' => 'Выполнение обязательств', 'usefulness' => 'Практическая полезность',
            'feedback' => 'Реакция на замечания']
        : ['task' => 'Предоставление согласованных данных', 'commitments' => 'Соблюдение условий',
            'communication' => 'Своевременность ответов', 'usefulness' => 'Вовлечённость',
            'feedback' => 'Приёмка и обратная связь'];
}

function adReviewAvailable(array $p): bool
{
    $trial = $p['ad']['trial'] ?? null;
    return $trial && in_array($trial['status'], ['complete', 'closed'], true) && ($trial['fundedAt'] ?? null) !== null;
}

function adReviewsReleased(array $p): bool
{
    $reviews = $p['ad']['reviews'] ?? [];
    $closedAt = $p['ad']['trial']['closedAt'] ?? null;
    return count($reviews) === 2 || ($closedAt && strtotime($closedAt) <= time() - 14 * 86400);
}

function adWeighted(array $components, array $weights): ?float
{
    $sum = $weight = 0.0;
    foreach ($weights as $key => $w) {
        if (!isset($components[$key])) continue;
        $sum += $components[$key] * $w;
        $weight += $w;
    }
    return $weight ? round($sum / $weight, 1) : null;
}

function adReputation(array $d, array $u, string $industry): array
{
    $n = $s = 0;
    $score = $weight = 0.0;
    $cases = [];
    foreach ($d['projects'] as $p) {
        if (!in_array($u['id'], [$p['owner'], $p['executor']], true)) continue;
        $trial = $p['ad']['trial'] ?? null;
        if (!$trial || $trial['status'] !== 'complete') continue;
        $verdict = $trial['verdict'] ?? 'inconclusive';
        if (!in_array($verdict, ['passed', 'failed', 'critical'], true)) continue;
        $case = $p['ad']['case'] ?? null;
        if (!empty($case['revoked'])) continue;
        $n++;
        $s += $verdict === 'passed' ? 1 : 0;
        if ($case && count($p['ad']['caseShare'] ?? []) === 2) {
            $cases[] = $case;
        }

        $sameIndustry = $industry === $p['industry'];
        $age = max(0, (time() - strtotime($trial['closedAt'])) / 86400);
        $review = adReviewsReleased($p) ? ($p['ad']['reviews'][$u['role'] === 'business' ? 'it' : 'business']['answers'] ?? []) : [];
        $numbers = ['yes' => 100, 'partly' => 50, 'no' => 0];
        $kpi = $u['role'] === 'it' ? ($verdict === 'passed' ? 100 : 0) : null;
        $projectScore = adWeighted(['kpi' => $kpi,
            'quality' => $numbers[$review['usefulness'] ?? ''] ?? null,
            'commitments' => $numbers[$review['commitments'] ?? ''] ?? null,
            'communication' => $numbers[$review['communication'] ?? ''] ?? null,
            'feedback' => $numbers[$review['feedback'] ?? ''] ?? null,
        ], ['kpi' => .30, 'quality' => .25, 'commitments' => .20, 'communication' => .15, 'feedback' => .10]);
        if ($projectScore === null) continue;
        $quality = $review ? 1 : .75;
        $relevance = $sameIndustry ? 1 : .5;
        $w = $quality * $relevance * (2 ** (-$age / 365));
        $score += $w * $projectScore;
        $weight += $w;
    }
    return [
        'reputation' => $weight ? round($score / $weight, 1) : null,
        'evidence' => $n ? round(100 * $n / ($n + 4), 1) : null,
        'success' => $n ? round(100 * ($s + 2) / ($n + 4), 1) : null,
        'n' => $n, 's' => $s, 'cases' => $cases,
    ];
}

function adTechnologyFit(array $p, array $u): ?float
{
    $target = $p['title'].' '.$p['problem'].' '.$p['description'];
    $variants = [
        ['документ|накладн|отчёт|отчет', 'документ|данн|интеграц'],
        ['чат|клиент|обращен|покупател|ответ', 'автоматизац|интеграц|сопровож'],
        ['качество|дефект|брак', 'ml|аналит|данн'],
        ['логист|маршрут|склад', 'интеграц|аналит|данн'],
    ];
    $signals = array_filter($variants, fn($signal) => preg_match('/'.$signal[0].'/ui', $target));
    if (!$signals || trim($u['skills'] ?? '') === '') return null;
    $matches = array_filter($signals, fn($signal) => preg_match('/'.$signal[1].'/ui', $u['skills']));
    return round(100 * count($matches) / count($signals), 1);
}

function adCandidates(array $d, array $p): array
{
    $fits = [];
    $labels = [
        'tech' => 'Технологии', 'industry' => 'Отрасль', 'experience' => 'Опыт',
        'reputation' => 'Репутация', 'communication' => 'Коммуникация',
        'budget' => 'Бюджет', 'availability' => 'Доступность',
    ];
    foreach ($d['users'] as $u) {
        if ($u['role'] !== 'it') continue;
        $profile = adProvider($u);
        $busy = count(array_filter($d['projects'], fn($project) =>
            $project['id'] !== $p['id'] && $project['executor'] === $u['id'] &&
            in_array($project['stage'], ['matched', 'pilot', 'review', 'rejected'], true) &&
            ($project['ad']['trial']['status'] ?? '') !== 'closed'));
        $available = $profile['slots'] - $busy;
        if ($available <= 0 || $profile['hours'] <= 0) continue;
        if ($p['budget'] !== null && $profile['budget'] !== null && $profile['budget'] > $p['budget']) continue;
        $tech = adTechnologyFit($p, $u);
        if ($tech === 0.0 && !$profile['mentor']) continue;
        $r = adReputation($d, $u, $p['industry']);
        $industry = in_array($p['industry'], $profile['industries'], true) ? 100 : null;
        $matchingCases = count(array_filter($r['cases'], fn($case) => $case['industry'] === $p['industry']));
        $values = [
            'tech' => $tech, 'industry' => $industry, 'experience' => $matchingCases ? min(100, 25 * $matchingCases) : null,
            'reputation' => $r['reputation'], 'communication' => null,
            'budget' => $profile['budget'] !== null && $p['budget'] !== null ? 100 : null, 'availability' => 100,
        ];
        $score = adWeighted($values, ['tech' => .25, 'industry' => .20, 'experience' => .15, 'reputation' => .15,
            'communication' => .10, 'budget' => .10, 'availability' => .05]);
        if ($tech === null && $industry === null && !$profile['mentor']) continue;
        $fits[] = compact('u', 'r', 'score', 'profile', 'available', 'labels', 'values') + ['user' => $u];
    }
    usort($fits, fn($a, $b) => ($b['score'] <=> $a['score']) ?: ($a['user']['id'] <=> $b['user']['id']));
    return $fits;
}

function adTrustPost(string $action, array &$d, array &$p, array $u): void
{
    if ($action === 'ad_match_wait') {
        if (!canBusiness($p, $u) || $p['stage'] !== 'new' || adCandidates($d, $p)) fail('Проверьте актуальные предложения для задачи.');
        adProjectEvent($d, $p, 'matching.failed');
        return;
    }
    if ($action === 'ad_trust_appeal' || $action === 'ad_trust_appeal_resolve') {
        adTrustAppeal($action, $d, $p, $u);
        return;
    }
    if ($action === 'ad_case_revoke') {
        $case = &$p['ad']['case'];
        if ($u['role'] !== 'operator' || !$case || isset($case['revoked'])) fail('Отзыв доказательства недоступен.');
        $case['revoked'] = ['reason' => adText($_POST['reason'] ?? '', 1000, true), 'actor' => $u['id'], 'at' => date('c')];
        adProjectEvent($d, $p, 'evidence.revoked', $case['version']);
        logEvent($p, $u, 'Доказательство отозвано оператором');
        return;
    }
    if ($action === 'ad_match_select') {
        if (!canBusiness($p, $u) || isset($p['ad']['trial'])) fail('Закрепить команду можно до согласования пилота.');
        requireStage($p, ['new', 'matched']);
        $id = adInt($_POST['executor'] ?? null, 1, PHP_INT_MAX);
        if ($p['executor'] === $id) return;
        $available = array_column(array_column(adCandidates($d, $p), 'user'), 'id');
        if (!in_array($id, array_slice($available, 0, 3), true)) fail('Исполнитель сейчас недоступен для этой задачи.');
        $p['executor'] = $id;
        $p['stage'] = 'matched';
        logEvent($p, $u, 'Выбрана команда: '.$d['users'][$id]['company']);
        adProjectEvent($d, $p, 'team.selected', (string)$id);
        adProviderEvent($d, $d['users'][$id], 'provider.profiled', '1', $p['industry']);
        adProviderEvent($d, $d['users'][$id], 'provider.available', '1', $p['industry']);
        adProviderEvent($d, $d['users'][$id], 'provider.matched', (string)$p['id'], $p['industry'], $p['id']);
        return;
    }

    $role = $u['role'];
    if (!canBusiness($p, $u) && !canIT($p, $u)) fail('Действие доступно участникам сделки.');
    if ($action === 'ad_case_share') {
        if (empty($p['ad']['case']) || !empty($p['ad']['case']['revoked'])) fail('Подтверждённый кейс недоступен.');
        if (($_POST['decision'] ?? '') === 'share') {
            $p['ad']['caseShare'][$role] = date('c');
            logEvent($p, $u, 'Разрешена публикация обезличенной карточки');
        } else {
            unset($p['ad']['caseShare'][$role]);
            logEvent($p, $u, 'Отозвано разрешение на публикацию карточки');
        }
        return;
    }
    if (!adReviewAvailable($p)) fail('Отзывы доступны после завершения сделки.');
    $previous = $p['ad']['reviews'][$role] ?? null;
    if ($previous && adReviewsReleased($p)) fail('Опубликованный отзыв можно оспорить по доказательствам.');
    $submitted = $_POST['review'] ?? [];
    if (!is_array($submitted)) fail('Проверьте ответы.');
    $answers = [];
    foreach (adReviewFields($role) as $key => $_) {
        $answers[$key] = adChoice($submitted[$key] ?? null, ['yes', 'partly', 'no', 'unknown']);
    }
    $p['ad']['reviews'][$role] = [
        'author' => $u['id'], 'at' => date('c'), 'answers' => $answers,
        'comment' => adText($_POST['comment'] ?? '', 1000), 'source' => 'Участник сделки',
        'history' => $previous ? [...($previous['history'] ?? []), array_diff_key($previous, ['history' => true])] : [],
    ];
    adProjectEvent($d, $p, 'review.submitted', $role);
}

function adTrustView(): void
{
    global $U, $D;
    head('Подбор исполнителя');
    if ($U['role'] === 'it') {
        $profile = adProvider($U);
        echo '<details class="sheet"><summary>Доступность и отрасли вашего профиля</summary>'.formStart('ad_provider_save', 'match.php');
        echo '<fieldset class="ad-options"><legend>Отрасли</legend>';
        foreach (adIndustries() as $industry) {
            echo '<label><input type="checkbox" name="industries[]" value="'.e($industry).'"'.
                (in_array($industry, $profile['industries'], true) ? ' checked' : '').'> '.e($industry).'</label>';
        }
        echo '</fieldset>'.adNumericField('Слотов для проектов', 'slots', $profile['slots'], 0, 100, true, '1').
            adNumericField('Доступные часы', 'hours', $profile['hours'], 0, 2000, true, '1').
            adNumericField('Минимальный бюджет, ₽', 'budget', $profile['budget'], 1, 100000000).
            adOptions('Формат', 'mentor', ['no' => 'Самостоятельно', 'yes' => 'С наставником'], $profile['mentor'] ? 'yes' : 'no').
            adSubmit('Сохранить доступность').'</form></details>';
    }
    $p = selectProject();
    if (!$p) return;
    $ret = adProjectUrl('match', $p);
    $candidates = adCandidates($D, $p);
    echo '<div class="sheet"><h2>'.e($p['title']).'</h2><p>Текущая команда: '.e(userName($p['executor'])).'</p>';
    if (!$candidates) {
        echo '<p>По заданным условиям доступных команд пока нет.</p>';
        if (canBusiness($p, $U) && $p['stage'] === 'new') {
            echo actionBtn('ad_match_wait', $ret, $p['id'], 'Зафиксировать отсутствие команды', 'ghost');
        }
    }
    echo '<div class="teamgrid">';
    foreach (array_slice($candidates, 0, 3) as $candidate) {
        $u = $candidate['user'];
        $r = $candidate['r'];
        echo '<article class="team"><h3>'.e($u['company']).'</h3>';
        $skills = str_replace(' · ', ', ', $u['skills']);
        if ($skills !== '') echo '<p>Заявленные навыки: '.e($skills).'</p>';
        echo '<p>Отрасли: '.e(implode(', ', $candidate['profile']['industries'])).'</p>';
        if ($candidate['profile']['mentor']) echo '<p>Формат с наставником.</p>';
        echo '<p><b>Соответствие: '.e($candidate['score']).' из 100</b></p>';
        foreach (['reputation' => 'Репутация', 'evidence' => 'Достаточность доказательств', 'success' => 'Сглаженная доля успехов'] as $key => $label) {
            echo '<p>'.e($label).': '.e($r[$key] === null ? 'Недостаточно данных' : $r[$key].'%').'</p>';
        }
        echo '<details><summary>Из чего складывается подбор</summary><ul>';
        foreach ($candidate['values'] as $key => $value) {
            echo '<li>'.e($candidate['labels'][$key]).': '.e($value === null ? 'Нет данных' : $value.' из 100').'</li>';
        }
        echo '</ul></details>';
        foreach (array_slice($r['cases'], 0, 2) as $case) {
            echo '<p><b>'.e($case['industry']).'</b><br>'.e($case['kpi']).' '.e($case['unit']).'. '.e($case['source']).'</p>';
        }
        if (canBusiness($p, $U) && !isset($p['ad']['trial']) && in_array($p['stage'], ['new', 'matched'], true) && $p['executor'] !== $u['id']) {
            echo actionBtn('ad_match_select', $ret, $p['id'], 'Выбрать команду', 'gold', ['executor' => $u['id']]);
        }
        echo '</article>';
    }
    echo '</div>';
    if ($p['executor'] !== null) echo '<p>'.linkbtn(adProjectUrl('pilot', $p), 'Перейти к пилоту').'</p>';
    echo '</div>';
    adCaseView($p, $U);
}

function adCaseView(array $p, array $u): void
{
    $case = $p['ad']['case'] ?? null;
    $ret = adProjectUrl('match', $p);
    $party = canBusiness($p, $u) || canIT($p, $u);
    if ($case) {
        echo '<section class="sheet"><h2>'.(isset($case['revoked']) ? 'Доказательство отозвано' : 'Подтверждённый кейс').'</h2><p>'.e($case['industry']).', '.e($case['kpi']).' '.e($case['unit']).'</p>';
        echo '<p>Метод: '.e($case['method']).'</p><p>Вклад: '.e($case['contribution']).'</p><p>Источник: '.e($case['source']).', '.e($case['date']).'</p>';
        echo '<p>'.(count($p['ad']['caseShare'] ?? []) === 2 ? 'Обезличенная карточка доступна в подборе.' : 'Карточка доступна участникам проекта.').'</p>';
        if (isset($case['revoked'])) {
            echo '<p>Основание отзыва: '.e($case['revoked']['reason']).'</p>';
        } elseif ($u['role'] === 'operator') {
            echo '<details><summary>Отозвать доказательство</summary>'.formStart('ad_case_revoke', $ret, $p['id']).
                adArea('Основание', 'reason', '', true).adSubmit('Отозвать', 'ghost').'</form></details>';
        } elseif ($party) {
            $allowed = isset($p['ad']['caseShare'][$u['role']]);
            echo actionBtn('ad_case_share', $ret, $p['id'], $allowed ? 'Отозвать согласие' : 'Разрешить публикацию карточки',
                'ghost', ['decision' => $allowed ? 'withdraw' : 'share']);
        }
        echo '</section>';
    }
    if (!adReviewAvailable($p)) return;

    $reviews = $p['ad']['reviews'] ?? [];
    echo '<section class="sheet"><h2>Отзывы участников</h2>';
    $labels = ['yes' => 'Да', 'partly' => 'Частично', 'no' => 'Нет', 'unknown' => 'Не могу оценить'];
    foreach ($reviews as $role => $review) {
        if (!adReviewsReleased($p) && $role !== $u['role'] && $u['role'] !== 'operator') continue;
        echo '<article><h3>'.e(roleName($role)).'</h3><dl class="ad-facts">';
        foreach ($review['answers'] as $key => $value) {
            echo '<dt>'.e(adReviewFields($role)[$key]).'</dt><dd>'.e($labels[$value]).'</dd>';
        }
        echo '</dl><p>'.e($review['comment']).'</p></article>';
    }
    if ($party && (!isset($reviews[$u['role']]) || !adReviewsReleased($p))) {
        echo '<p>Отзывы откроются второй стороне после двух оценок или через 14 дней после завершения.</p>';
        echo formStart('ad_review', $ret, $p['id']);
        $own = $reviews[$u['role']] ?? [];
        foreach (adReviewFields($u['role']) as $field => $label) {
            echo adOptions($label, 'review['.$field.']', $labels, $own['answers'][$field] ?? 'unknown');
        }
        echo adArea('Конкретная ситуация', 'comment', $own['comment'] ?? '').
            adSubmit($own ? 'Уточнить отзыв' : 'Оставить отзыв').'</form>';
    }
    echo '</section>';
    adTrustAppealView($p, $u);
}

function adTrustAppeal(string $action, array &$d, array &$p, array $u): void
{
    if ($action === 'ad_trust_appeal') {
        if (!adReviewAvailable($p) || (!canBusiness($p, $u) && !canIT($p, $u))) fail('Апелляция доступна участникам завершённого пилота.');
        if (isset($p['ad']['appeals'][$u['role']])) fail('Апелляция этого участника уже зарегистрирована.');
        $p['ad']['appeals'][$u['role']] = [
            'actor' => $u['id'], 'reason' => adText($_POST['reason'] ?? '', 1000, true),
            'evidence' => adText($_POST['evidence'] ?? '', 1000, true), 'at' => date('c'),
        ];
        adProjectEvent($d, $p, 'appeal.opened', $u['role']);
        return;
    }
    $role = adChoice($_POST['side'] ?? null, ['business', 'it']);
    if ($u['role'] !== 'operator' || !isset($p['ad']['appeals'][$role]) || isset($p['ad']['appeals'][$role]['resolution'])) {
        fail('Эту апелляцию можно рассмотреть один раз от имени оператора.');
    }
    $p['ad']['appeals'][$role]['resolution'] = [
        'decision' => adChoice($_POST['decision'] ?? null, ['uphold', 'recheck']),
        'reason' => adText($_POST['reason'] ?? '', 1000, true), 'actor' => $u['id'], 'at' => date('c'),
    ];
    adProjectEvent($d, $p, 'appeal.resolved', $role);
}

function adTrustAppealView(array $p, array $u): void
{
    $ret = adProjectUrl('match', $p);
    $appeals = $p['ad']['appeals'] ?? [];
    foreach ($appeals as $role => $appeal) {
        if ($u['role'] !== 'operator' && $u['role'] !== $role) continue;
        echo '<section class="sheet"><h2>Апелляция</h2><p>'.e($appeal['reason']).'</p><p>'.e($appeal['evidence']).'</p>';
        if (isset($appeal['resolution'])) {
            $r = $appeal['resolution'];
            echo '<p>'.e($r['decision'] === 'recheck' ? 'Проверить заново. '.$r['reason'] : 'Запись сохранена. '.$r['reason']).'</p>';
        } elseif ($u['role'] === 'operator') {
            echo formStart('ad_trust_appeal_resolve', $ret, $p['id']).hid('side', $role).
                adOptions('Решение', 'decision', ['uphold' => 'Сохранить запись', 'recheck' => 'Назначить повторную проверку']).
                adArea('Заключение по доказательствам', 'reason', '', true).adSubmit('Сохранить заключение').'</form>';
        } else {
            echo '<p>Ожидает рассмотрения.</p>';
        }
        echo '</section>';
    }
    if ((canBusiness($p, $u) || canIT($p, $u)) && !isset($appeals[$u['role']])) {
        echo '<details class="sheet"><summary>Подать апелляцию</summary>'.formStart('ad_trust_appeal', $ret, $p['id']).
            adArea('Что требует проверки', 'reason', '', true).adArea('Доказательства', 'evidence', '', true).
            adSubmit('Подать апелляцию', 'ghost').'</form></details>';
    }
}
