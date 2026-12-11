<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function adBestAllocation(array $jobs, array $capacities, int $position = 0): array
{
    if (!isset($jobs[$position])) return ['score' => 0.0, 'teams' => []];
    $job = $jobs[$position];
    $best = adBestAllocation($jobs, $capacities, $position + 1);
    foreach ($job['offers'] as $team => $score) {
        $limit = $capacities[$team] ?? ['slots' => 0, 'hours' => 0];
        if ($limit['slots'] < 1 || $limit['hours'] < $job['hours']) continue;
        $left = $capacities;
        $left[$team]['slots']--;
        $left[$team]['hours'] -= $job['hours'];
        $candidate = adBestAllocation($jobs, $left, $position + 1);
        $candidate['score'] += $score;
        $candidate['teams'][$job['id']] = $team;
        if ($candidate['score'] > $best['score']) $best = $candidate;
    }
    return $best;
}

function adManagementAction(string $action, array &$d, array $u): void
{
    if ($u['role'] !== 'operator') fail('Планирование доступно оператору.');
    if ($action === 'ad_target_save') {
        $industry = adChoice($_POST['industry'] ?? null, adIndustries());
        $stage = adChoice($_POST['stage'] ?? null, ['identify', 'expand', 'engage', 'advocate']);
        $account = adText($_POST['account'] ?? '', 180, true);
        $roles = adText($_POST['roles'] ?? '', 300, true);
        $offer = adText($_POST['offer'] ?? '', 1000, true);
        $key = hash('sha256', $industry."\n".$account);
        $d['pilotAd']['targetAccounts'][$key] ??= ['industry' => $industry, 'account' => $account, 'history' => []];
        $records = &$d['pilotAd']['targetAccounts'][$key]['history'];
        $last = $records ? $records[array_key_last($records)] : [];
        if (($last['stage'] ?? null) === $stage && $last['roles'] === $roles && $last['offer'] === $offer) return;
        $records[] = compact('stage', 'roles', 'offer') + ['actor' => $u['id'], 'at' => date('c')];
        return;
    }
    $selection = $_POST['allocation'] ?? [];
    if (!is_array($selection) || count($selection) !== 3) fail('Выберите задачи для расчёта.');
    $jobs = $capacities = $titles = $teamNames = [];
    foreach ($selection as $item) {
        $id = adInt($item['id'] ?? null, 0, PHP_INT_MAX);
        if (!$id) continue;
        if (isset($titles[$id])) fail('В расчёте задача может участвовать только один раз.');
        $p = $d['projects'][$id] ?? null;
        if (!$p || $p['stage'] !== 'new' || !isset($p['ad']['passport'])) fail('Выберите подтверждённую задачу без команды.');
        $hours = adInt($item['hours'] ?? null, 1, 2000);
        $offers = [];
        foreach (array_slice(adCandidates($d, $p), 0, 3) as $candidate) {
            $team = $candidate['user']['id'];
            $offers[$team] = $candidate['score'];
            $capacities[$team] = ['slots' => $candidate['available'], 'hours' => $candidate['profile']['hours']];
            $teamNames[$team] = $candidate['user']['company'];
        }
        $titles[$id] = $p['title'];
        $jobs[] = compact('id', 'offers', 'hours');
    }
    if (!$jobs) fail('Добавьте хотя бы одну задачу с оценкой часов.');
    $result = adBestAllocation($jobs, $capacities);
    $_SESSION['pilotAdAllocation'] = [
        'score' => $result['score'],
        'jobs' => array_map(static function (array $job) use ($titles, $teamNames, $result): array {
            $team = $result['teams'][$job['id']] ?? null;
            return ['id' => $job['id'], 'title' => $titles[$job['id']], 'hours' => $job['hours'],
                'team' => $team ? $teamNames[$team] : null];
        }, $jobs),
    ];
}

function adManagementView(array $d, array $projects): void
{
    $available = [0 => 'Пропустить'];
    foreach ($projects as $p) {
        if ($p['stage'] === 'new') $available[$p['id']] = $p['title'];
    }
    $proposal = $_SESSION['pilotAdAllocation'] ?? null;
    if (count($available) > 1 || $proposal) {
        echo '<details class="sheet"'.($proposal ? ' open' : '').'><summary>Предложение по распределению задач</summary>';
        if ($proposal) {
            echo '<ul>';
            foreach ($proposal['jobs'] as $job) {
                echo '<li>'.e($job['title']).' ('.e($job['hours']).' ч): '.e($job['team'] ?? 'Нет свободной команды').'</li>';
            }
            echo '</ul><p>Сумма соответствия: '.e(round($proposal['score'], 1)).'. Назначение подтверждает заказчик.</p>';
        }
        if (count($available) > 1) {
            echo formStart('ad_allocation_calculate', 'funnel.php');
            for ($n = 0; $n < 3; $n++) {
                echo '<fieldset class="ad-options"><legend>Задача '.($n + 1).'</legend>'.
                    adOptions('Подтверждённая задача', 'allocation['.$n.'][id]', $available, 0).
                    adNumericField('Оценка часов исполнителя', 'allocation['.$n.'][hours]', null, 1, 2000, false, '1').'</fieldset>';
            }
            echo adSubmit('Рассчитать распределение').'</form>';
        }
        echo '</details>';
    }

    $labels = [
        'identify' => 'Определить предприятие и потребность', 'expand' => 'Уточнить участников решения',
        'engage' => 'Сформулировать адресное предложение', 'advocate' => 'Развивать отношения и проверять эффект',
    ];
    $industries = adIndustries();
    echo '<details class="sheet"><summary>Целевые предприятия (ABM)</summary>';
    echo '<p>Для розницы проверьте повторяющиеся обращения, измеримые трудозатраты и доступ к ЛПР. Для производства проверьте простои, брак или контроль качества.</p>';
    echo formStart('ad_target_save', 'funnel.php').adOptions('Отрасль', 'industry', array_combine($industries, $industries)).
        field('Предприятие', 'account').field('Участники решения', 'roles').adOptions('Шаг', 'stage', $labels).
        adArea('Потребность, предложение и способ проверки', 'offer', '', true).adSubmit('Сохранить план').'</form>';
    foreach (array_slice(array_reverse($d['pilotAd']['targetAccounts'] ?? []), 0, 10) as $entry) {
        $last = $entry['history'][array_key_last($entry['history'])];
        echo '<article class="ad-stage"><h3>'.e($entry['account']).'</h3><p>'.e($entry['industry']).', '.e($labels[$last['stage']]).
            '</p><p>'.e($last['roles']).'. '.e($last['offer']).'</p></article>';
    }
    echo '</details>';
}
