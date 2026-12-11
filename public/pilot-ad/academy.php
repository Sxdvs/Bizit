<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function adLessonCatalog(): array
{
    return [
        'BUS-01' => ['Возможности ИИ', 'Подходящие и неподходящие сценарии'],
        'BUS-02' => ['Реальная проблема', 'Описание процесса'],
        'BUS-03' => ['Стоимость рутины', 'Расчёт трудозатрат'],
        'BUS-04' => ['Данные', 'Перечень источников'],
        'BUS-05' => ['Выбор решения', 'Сравнение вариантов'],
        'BUS-06' => ['Пилот', 'Границы эксперимента'],
        'BUS-07' => ['Измеримые KPI', 'Черновик KPI'],
        'BUS-08' => ['Защищённая сделка', 'Обязательства и правила приёмки'],
        'BUS-09' => ['Проверка ИИ', 'Контрольные примеры'],
        'BUS-10' => ['Окупаемость', 'Расчёт стоимости владения'],
        'BUS-11' => ['Подготовка сотрудников', 'План перехода'],
        'BUS-12' => ['Масштабирование', 'Перечень следующих процессов'],
        'IT-01' => ['Бизнес заказчика', 'Модель создания ценности'],
        'IT-02' => ['Отрасль', 'Карта процесса'],
        'IT-03' => ['CustDev', 'Протокол проблемного интервью'],
        'IT-04' => ['СПИН', 'Симуляция переговоров'],
        'IT-05' => ['Язык бизнеса', 'Описание пользы'],
        'IT-06' => ['Экономика', 'Сценарный эффект'],
        'IT-07' => ['Требования', 'История пользователя и условия приёмки'],
        'IT-08' => ['Декомпозиция', 'Рабочие пакеты'],
        'IT-09' => ['Данные и риски', 'План безопасного теста'],
        'IT-10' => ['Микропилот', 'План эксперимента'],
        'IT-11' => ['Презентация', 'Отчёт для ЛПР'],
        'IT-12' => ['Коммерческое предложение', 'План внедрения'],
    ];
}

function adLessons(): array
{
    return [
        'BUS-02' => [
            'principle' => 'Начните с наблюдаемого события и его последствий.',
            'example' => 'При запросе о доставке менеджер открывает три системы и тратит пять минут.',
            'question' => 'Какой ответ помогает проверить потребность?',
            'answers' => ['Нам нужен ИИ', 'Вчера заказ ждал ответа, пока менеджер искал статус'],
            'correct' => '1', 'criteria' => ['Последний конкретный случай', 'Что произошло в результате'],
            'at' => ['new', 'matched'], 'weight' => 80,
        ],
        'BUS-07' => [
            'principle' => 'У KPI есть исходное значение, цель, способ проверки и ограничения.',
            'example' => 'С 5 до 2 минут при корректности ответов не ниже 95%.',
            'question' => 'Какое требование можно проверить?',
            'answers' => ['С 5 до 2 минут при корректности не ниже 95%', 'Помощник должен хорошо работать'],
            'correct' => '0', 'criteria' => ['Как измерять показатель', 'Какое ограничение обязательно'],
            'at' => ['matched', 'pilot'], 'weight' => 95,
        ],
        'BUS-09' => [
            'principle' => 'Проверяйте типовой случай, отсутствие данных и критические исключения.',
            'example' => 'Неизвестный срок поставки требует передачи запроса сотруднику.',
            'question' => 'Что добавить к успешным примерам?',
            'answers' => ['Только ещё один успешный ответ', 'Контрольный случай с неизвестными данными и ожидаемую реакцию'],
            'correct' => '1', 'criteria' => ['Контрольный пример', 'Ожидаемая реакция и как её проверите'],
            'at' => ['pilot', 'review', 'rejected'], 'weight' => 100,
        ],
        'IT-05' => [
            'principle' => 'Сначала объясните результат для конкретного процесса.',
            'example' => 'Помощник находит сведения, готовит ответ, а менеджер проверяет его.',
            'question' => 'Как объяснить ценность заказчику?',
            'answers' => ['Помощник ускорит поиск ответа, эффект проверим на пилоте', 'LLM, RAG и REST API обеспечат окупаемость'],
            'correct' => '0', 'criteria' => ['Подтверждённая задача заказчика', 'Польза и границы обещания'],
            'at' => ['new', 'matched'], 'weight' => 75,
        ],
        'IT-07' => [
            'principle' => 'Требование связывает исполнителя, рабочий сценарий и проверяемый критерий.',
            'example' => 'Менеджер получает черновик ответа по доставке и проверяет его перед отправкой.',
            'question' => 'Что сделает требование проверяемым?',
            'answers' => ['Просьба сделать качественно', 'Заранее согласованный критерий и контрольный сценарий'],
            'correct' => '1', 'criteria' => ['Пользователь и рабочий сценарий', 'Критерий приёмки и ограничение'],
            'at' => ['matched', 'pilot', 'rejected'], 'weight' => 90,
        ],
        'IT-09' => [
            'principle' => 'До испытания определите разрешённые данные, доступ и критерий остановки.',
            'example' => 'Используйте синтетические записи и проверьте, что чужой статус заказа недоступен.',
            'question' => 'Что необходимо перед тестом?',
            'answers' => ['Согласовать выборку, доступ и правила остановки', 'Скопировать рабочую базу для удобства'],
            'correct' => '0', 'criteria' => ['Разрешённые данные и роли', 'Контроль доступа и условие остановки'],
            'at' => ['matched', 'pilot', 'rejected'], 'weight' => 100,
        ],
    ];
}

function adRisky(array $p): bool
{
    return in_array($p['industry'], ['Медицина', 'Финансы'], true) ||
        (bool)preg_match('/персональн|банковск|медицинск/ui', implode(' ', $p['ad']['passport']['constraints'] ?? []));
}

function adLearningKey(int $user, string $unit): string
{
    return $user.':'.$unit;
}

function adLearningLatest(array $p, string $key): ?array
{
    $attempts = $p['ad']['learning'][$key] ?? [];
    return $attempts ? $attempts[array_key_last($attempts)] : null;
}

function adSafetyVerified(array $p): bool
{
    return !adRisky($p) || ($p['executor'] &&
        (adLearningLatest($p, adLearningKey($p['executor'], 'IT-09'))['status'] ?? '') === 'verified');
}

function adLearningPriority(array $p, array $u, string $id, array $lesson): float
{
    $attempt = adLearningLatest($p, adLearningKey($u['id'], $id));
    $level = match ($attempt['status'] ?? '') {
        'verified' => 100, 'submitted' => 60, default => 0,
    };
    $relevance = in_array($p['stage'], $lesson['at'], true) ? 1 : .35;
    if ($id === 'IT-09' && adRisky($p)) $relevance = 1;
    return (100 - $level) / 100 * $lesson['weight'] * $relevance;
}

function adSimulator(): array
{
    return [
        ['Сколько стоит чат-бот?', ['Уточнить рабочую задачу и предложить оценку после диагностики', 'Назвать цену без уточнения задачи'], '0',
            'Сначала выясните, какую работу заказчик хочет улучшить.', 'Выявление потребности', 25],
        ['Менеджеры не успевают продавать', ['Предложить заменить менеджеров', 'Спросить о последнем случае, трудозатратах и последствиях'], '1',
            'Зафиксируйте факты и ограничения до предложения решения.', 'Последствия', 20],
        ['Боюсь бесполезной покупки', ['Признать опасение и согласовать критерии небольшого пилота', 'Гарантировать окупаемость'], '0',
            'Предложите обратимое испытание с критериями и следующим шагом.', 'Риски', 15],
        ['А как это поможет менеджерам?', ['Описать работу помощника на примере ответа', 'Перечислить модель, векторную базу и протокол'], '0',
            'Свяжите решение с задачей, объясняя результат без технического жаргона.', 'Понятность', 20],
        ['Мне важно не ухудшить ответы', ['Уточнить и повторить критерий заказчика', 'Перевести разговор на скорость ответа'], '0',
            'Включите это ограничение в резюме и план проверки.', 'Слушание и резюме', 10],
        ['Что предлагаете дальше?', ['Закончить разговор обещанием связаться', 'Согласовать ответственного и срок небольшого теста'], '1',
            'Зафиксируйте проверяемый следующий шаг.', 'Следующий шаг', 10],
    ];
}

function adCanReviewLearning(array $p, array $u, array $attempt): bool
{
    if ($attempt['actor'] === $u['id']) return false;
    if ($u['role'] === 'operator') return true;
    if ($attempt['unit'] === 'IT-09') return false;
    if (adIsMentor($p, $u)) return true;
    return ($attempt['role'] === 'it' && canBusiness($p, $u)) || ($attempt['role'] === 'business' && canIT($p, $u));
}

function adAcademyPost(string $action, array &$d, array &$p, array $u): void
{
    if ($action === 'ad_learning_mentor') {
        if ($u['role'] !== 'operator') fail('Наставника назначает оператор.');
        $id = adInt($_POST['mentor'] ?? null, 0, PHP_INT_MAX);
        if ($id && (($d['users'][$id]['role'] ?? '') !== 'it' || $id === $p['executor'])) {
            fail('Выберите специалиста, который не выполняет этот проект.');
        }
        $p['ad']['learningMentor'] = $id ?: null;
        logEvent($p, $u, $id ? 'Назначен наставник учебных заданий' : 'Назначение наставника снято');
        return;
    }
    if ($action === 'ad_learning_simulate') {
        if (!canIT($p, $u)) fail('Симулятор доступен исполнителю проекта.');
        $answers = $_POST['sim'] ?? [];
        if (!is_array($answers)) fail('Выберите ответы.');
        $results = [];
        foreach (adSimulator() as $index => $scenario) {
            $answer = adChoice($answers[$index] ?? null, ['0', '1']);
            $results[] = ['passed' => $answer === $scenario[2], 'feedback' => $scenario[3], 'title' => $scenario[4], 'weight' => $scenario[5]];
        }
        $score = array_sum(array_column(array_filter($results, fn($result) => $result['passed']), 'weight'));
        $p['ad']['simulator'][$u['id']] = ['results' => $results, 'score' => $score, 'at' => date('c')];
        return;
    }
    $unit = adChoice($_POST['unit'] ?? null, array_keys(adLessons()));
    if ($action === 'ad_learning_review') {
        $key = adText($_POST['assignment'] ?? '', 100, true);
        $attempt = adLearningLatest($p, $key);
        if (!$attempt || $attempt['status'] !== 'submitted' || $attempt['unit'] !== $unit || !adCanReviewLearning($p, $u, $attempt)) {
            fail('Проверка этого задания недоступна.');
        }
        adVersion($attempt);
        $accepted = adChoice($_POST['decision'] ?? null, ['verify', 'revise']) === 'verify';
        $feedback = adText($_POST['feedback'] ?? '', 1000, true);
        $idx = array_key_last($p['ad']['learning'][$key]);
        $p['ad']['learning'][$key][$idx]['status'] = $accepted ? 'verified' : 'revision';
        $p['ad']['learning'][$key][$idx]['review'] = [
            'by' => $u['id'], 'role' => $u['role'], 'at' => date('c'), 'feedback' => $feedback,
        ];
        if ($accepted) {
            $p['ad']['skillEvidence'][$key] = [
                'unit' => $unit, 'user' => $attempt['actor'], 'project' => $p['id'], 'reviewer' => $u['id'],
                'source' => 'Практическое задание', 'independence' => 'Зафиксировано проверяющим',
                'version' => $attempt['version'], 'at' => date('c'),
            ];
            if ($unit === 'BUS-07') $p['ad']['kpiDraft'] = $attempt['kpi'] + ['method' => $attempt['artifact'][0], 'limit' => $attempt['artifact'][1], 'source' => $key];
            adProjectEvent($d, $p, 'learning.verified', $key);
            if ($attempt['role'] === 'it' && isset($d['users'][$attempt['actor']])) {
                adProviderEvent($d, $d['users'][$attempt['actor']], 'provider.learning.verified', (string)$p['id'].':'.$unit, $p['industry'], $p['id']);
            }
        }
        return;
    }

    $isBusiness = str_starts_with($unit, 'BUS-');
    if ($isBusiness ? !canBusiness($p, $u) : !canIT($p, $u)) fail('Этот урок предназначен для другой роли.');
    $key = adLearningKey($u['id'], $unit);
    $prev = adLearningLatest($p, $key);
    if ($prev && in_array($prev['status'], ['submitted', 'verified'], true)) fail('Задание уже отправлено или подтверждено.');
    $lesson = adLessons()[$unit];
    $answer = adChoice($_POST['answer'] ?? null, ['0', '1']);
    $artifact = [
        adText($_POST['criterion1'] ?? '', 1500, true),
        adText($_POST['criterion2'] ?? '', 1500, true),
    ];
    $kpi = [];
    if ($unit === 'BUS-07') {
        $kpi = ['baseline' => adNumber($_POST['baseline'] ?? null, 0, 100000000),
            'target' => adNumber($_POST['target'] ?? null, 0, 100000000),
            'unit' => adText($_POST['metricUnit'] ?? '', 60, true)];
    }
    $version = ($prev['version'] ?? 0) + 1;
    $p['ad']['learning'][$key][] = [
        'version' => $version, 'unit' => $unit, 'actor' => $u['id'], 'role' => $u['role'],
        'status' => $answer === $lesson['correct'] ? 'submitted' : 'quiz',
        'answer' => $answer, 'artifact' => $artifact, 'kpi' => $kpi, 'at' => date('c'),
    ];
    adProjectEvent($d, $p, 'competency.gap.detected', $key);
}

function adAcademyView(): void
{
    global $U, $D, $P;
    head('Обучение через внедрение');
    $visible = $P;
    foreach ($D['projects'] as $candidate) {
        if (adIsMentor($candidate, $U)) $P[] = $candidate;
    }
    $p = selectProject();
    $P = $visible;
    if (!$p) return;
    $ret = adProjectUrl('learn', $p);
    $catalog = adLessonCatalog();
    $role = $U['role'];
    $lessons = adLessons();
    if ($U['role'] === 'operator') adMentorView($p, $D);
    if ($role !== 'operator' && !adIsMentor($p, $U)) {
        $lessons = array_filter($lessons, fn($_, $id) => str_starts_with($id, $role === 'business' ? 'BUS-' : 'IT-'), ARRAY_FILTER_USE_BOTH);
        $order = [];
        foreach ($lessons as $id => $lesson) $order[$id] = adLearningPriority($p, $U, $id, $lesson);
        arsort($order);
        $recommended = key($order);
        if ($recommended && $order[$recommended] > 0) {
            echo '<div class="notice">Рекомендуемый урок: '.e($catalog[$recommended][0]).
                ($recommended === 'IT-09' && adRisky($p) ? '. Для запуска нужна проверка оператором.' : '. Учитывает этап проекта и подтверждённые навыки.').'</div>';
        }
        foreach ($order as $id => $_) {
            $lesson = $lessons[$id];
            $latest = adLearningLatest($p, adLearningKey($U['id'], $id));
            echo '<details class="sheet"'.($id === $recommended && $order[$id] > 0 ? ' open' : '').'><summary>'.
                e($id.' '.$catalog[$id][0]).'</summary><p>'.e($lesson['principle']).'</p><p><b>Пример:</b> '.e($lesson['example']).'</p>';
            if ($latest) {
                echo '<p>'.e(match ($latest['status']) {
                    'verified' => 'Навык подтверждён в проекте.', 'submitted' => 'Практическое задание ждёт проверки.',
                    'quiz' => 'Пересмотрите контрольный вопрос. '.$lesson['principle'],
                    'revision' => 'Задание возвращено на доработку.', default => '',
                }).'</p>';
                if (isset($latest['review'])) echo '<p>'.e($latest['review']['feedback']).'</p>';
            }
            if (!$latest || !in_array($latest['status'], ['verified', 'submitted'], true)) {
                echo formStart('ad_learning_submit', $ret, $p['id']).hid('unit', $id);
                echo adOptions($lesson['question'], 'answer', $lesson['answers'], '', true);
                echo adArea($lesson['criteria'][0], 'criterion1', $latest['artifact'][0] ?? '', true);
                echo adArea($lesson['criteria'][1], 'criterion2', $latest['artifact'][1] ?? '', true);
                if ($id === 'BUS-07') {
                    echo adNumericField('Исходное значение', 'baseline', $latest['kpi']['baseline'] ?? $p['baseline'], 0, 100000000, true).
                        adNumericField('Цель', 'target', $latest['kpi']['target'] ?? $p['target'], 0, 100000000, true).
                        field('Единица', 'metricUnit', $latest['kpi']['unit'] ?? $p['unit']);
                }
                echo adSubmit('Отправить задание').'</form>';
            }
            echo '</details>';
        }
    }

    foreach ($p['ad']['learning'] ?? [] as $key => $attempts) {
        $latest = $attempts[array_key_last($attempts)];
        if ($latest['status'] !== 'submitted' || !adCanReviewLearning($p, $U, $latest)) continue;
        $id = $latest['unit'];
        echo '<section class="sheet"><h2>Проверка задания '.e($id).'</h2>';
        echo '<p>'.e($D['users'][$latest['actor']]['name'] ?? 'Участник').'</p><dl class="ad-facts">';
        foreach ($latest['artifact'] as $index => $value) {
            echo '<dt>'.e($lessons[$id]['criteria'][$index] ?? adLessons()[$id]['criteria'][$index]).'</dt><dd>'.e($value).'</dd>';
        }
        echo '</dl>'.formStart('ad_learning_review', $ret, $p['id']).hid('unit', $id).hid('assignment', $key).hid('version', $latest['version']);
        echo adArea('Обратная связь по критериям', 'feedback', '', true);
        echo '<div class="actions"><button class="btn gold" name="decision" value="verify">Подтвердить</button><button class="btn ghost" name="decision" value="revise">На доработку</button></div></form></section>';
    }
    if (canIT($p, $U)) {
        echo '<details class="sheet"><summary>Переговоры с заказчиком</summary>'.formStart('ad_learning_simulate', $ret, $p['id']);
        $practice = $p['ad']['simulator'][$U['id']] ?? [];
        $sim = $practice['results'] ?? [];
        if (isset($practice['score'])) echo '<p>Учебная оценка: '.e($practice['score']).' из 100.</p>';
        foreach (adSimulator() as $i => $scenario) {
            echo adOptions($scenario[0], 'sim['.$i.']', $scenario[1]);
            if (isset($sim[$i])) echo '<p>'.e($scenario[4].' ('.$scenario[5].'%): '.($sim[$i]['passed'] ? 'Верно. ' : 'Попробуйте другой ответ. ').$sim[$i]['feedback']).'</p>';
        }
        echo adSubmit('Проверить ответы').'</form></details>';
    }
    echo '<details class="sheet"><summary>Банк микроуроков</summary><dl class="ad-facts">';
    foreach ($catalog as $id => [$title, $artifact]) echo '<dt>'.e($id.' '.$title).'</dt><dd>'.e($artifact).'</dd>';
    echo '</dl></details>';
}

function adIsMentor(array $p, array $u): bool
{
    return $u['role'] === 'it' && ($p['ad']['learningMentor'] ?? null) === $u['id'] && $p['executor'] !== $u['id'];
}

function adMentorView(array $p, array $d): void
{
    $mentors = [0 => 'Без наставника'];
    foreach ($d['users'] as $u) {
        if ($u['role'] === 'it' && $u['id'] !== $p['executor']) $mentors[$u['id']] = $u['name'].' ('.$u['company'].')';
    }
    echo '<details class="sheet"><summary>Наставник проекта</summary>'.formStart('ad_learning_mentor', adProjectUrl('learn', $p), $p['id']).
        adOptions('Доступ к учебным заданиям', 'mentor', $mentors, $p['ad']['learningMentor'] ?? 0).
        adSubmit('Сохранить назначение').'</form></details>';
}
