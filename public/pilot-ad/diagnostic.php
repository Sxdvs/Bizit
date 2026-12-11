<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function adIndustries(): array
{
    return ['Розничная торговля', 'Производство', 'Сельское хозяйство', 'Медицина', 'Образование',
        'Строительство', 'Логистика', 'Общепит и гостиницы', 'Финансы', 'Услуги', 'Другое'];
}

function adQuestions(): array
{
    return [
        1 => ['В какой сфере работает компания?', adIndustries()],
        2 => ['Какова ваша роль?', ['Собственник', 'Директор', 'Руководитель подразделения', 'Сотрудник', 'IT-специалист', 'Другое']],
        3 => ['Чем занимается компания?'],
        4 => ['Какие процессы требуют внимания?', ['Продажи', 'Обращения', 'Документы', 'Персонал', 'Закупки', 'Производство', 'Склад', 'Аналитика', 'Прогнозирование', 'Другое']],
        5 => ['Что именно не устраивает в работе процесса?'],
        6 => ['Если улучшить только один процесс, какой выберете?'],
        7 => ['Вспомните последний случай, когда возникла проблема. Что произошло?'],
        8 => ['Как часто это происходит?', ['Ежедневно', 'Несколько раз в неделю', 'Несколько раз в месяц', 'Несколько раз в год', 'Впервые', 'Другое']],
        9 => ['Как сейчас справляетесь?', ['Вручную', 'Таблицы', 'Программы', 'Подрядчики', 'Дополнительная нагрузка', 'Никак', 'Другое']],
        10 => ['Что уже предпринимали?'],
        11 => ['Что помешало решить проблему окончательно?'],
        12 => ['К каким последствиям это приводит?'],
        13 => ['Сколько сотрудников, времени или денег уходит на этот процесс?'],
        14 => ['Что произойдёт, если оставить всё как есть?'],
        15 => ['Как выполняется задача от начала до конца? Кто и что делает?'],
        16 => ['Какие инструменты используются?'],
        17 => ['Какие данные уже сохраняются?'],
        18 => ['Какие ограничения нужно учитывать?'],
        19 => ['Какой результат ценнее всего?'],
        20 => ['По каким изменениям вы поймёте, что проблема решена?'],
        21 => ['Что обязательно должно остаться без изменений?'],
        22 => ['К какому сроку нужны первые результаты?'],
        23 => ['Кто принимает решение о внедрении?', ['Я', 'Руководитель', 'Несколько участников', 'Другое']],
        24 => ['Кто будет пользоваться результатом?'],
        25 => ['На каком этапе решение задачи?', ['Изучаем', 'Обсуждаем', 'Ищем подрядчика', 'Выделили бюджет', 'Пробуем другое']],
        26 => ['Согласован ли бюджет?'],
        27 => ['Какой следующий шаг удобен?', ['Описание', 'Готовые продукты', 'Оценка стоимости', 'Консультация', 'Согласование', 'Небольшой тест']],
    ];
}

function adDiagnosticPath(array $answers): array
{
    $path = [1, 2, 4, 6, 7, 8, 9, 12, 13, 15, 20, 23];
    $process = adKnown($answers[6] ?? '');
    if (array_key_exists(6, $answers) && ($process === '' || preg_match('/бот|чат|llm|\bии\b/ui', $process))) {
        array_splice($path, 4, 0, [5]);
    }
    if (array_key_exists(13, $answers) && adKnown($answers[13]) === '') {
        array_splice($path, array_search(13, $path, true) + 1, 0, [14]);
    }
    if (in_array($answers[1] ?? '', ['Медицина', 'Финансы'], true)) {
        array_splice($path, array_search(15, $path, true) + 1, 0, [17, 18]);
    }
    return $path;
}

function adKnown(string $value): string
{
    return in_array($value, ['', 'Не знаю'], true) ? '' : $value;
}

function adIndustryContext(string $industry): string
{
    return [
        'Розничная торговля' => 'Обращения, остатки и продажи. Можно измерять время ответа и его корректность.',
        'Производство' => 'Дефекты, простои и контроль качества. Можно измерять потери и пропуски дефектов.',
        'Сельское хозяйство' => 'Состояние растений и расход ресурсов. Учитывайте сезон и состав проверочной выборки.',
        'Медицина' => 'Административные процессы. Для демонстрации используйте синтетические данные.',
        'Образование' => 'Проверка работ и обратная связь. Сравните время и качество проверки.',
        'Строительство' => 'Сроки и сметы. Сравните отклонения от плана и трудозатраты.',
        'Логистика' => 'Задержки и затраты. Сравните сопоставимые маршруты или операции.',
        'Общепит и гостиницы' => 'Бронирования и обращения. Сравните время подтверждения и долю ошибок.',
        'Финансы' => 'Документы и отчётность. Для демонстрации используйте синтетические записи.',
    ][$industry] ?? 'Выберите один рабочий процесс и показатель, который можно измерить до и после.';
}

function adDiagnosticSample(): array
{
    return [1 => 'Розничная торговля', 2 => 'Руководитель подразделения', 3 => 'Интернет-магазин',
        4 => 'Обращения', 6 => 'Ответы на повторяющиеся вопросы покупателей',
        7 => 'Менеджеры долго искали сведения о товарах и доставке, часть клиентов ждала ответа.',
        8 => 'Ежедневно', 9 => 'Вручную', 12 => 'Задержки ответов и меньше времени на работу с клиентами.',
        13 => 'Пять менеджеров тратят примерно по три часа в день.',
        15 => 'Запрос клиента, ручной поиск в рабочих системах, ответ менеджера.',
        16 => '1С, Битрикс24 и таблицы', 17 => 'Товары, доставка и статусы заказов',
        18 => 'Конфиденциальность, доступ к статусам, контроль человеком.',
        19 => 'Сократить повторяющиеся трудозатраты и сохранить качество ответов.',
        20 => 'Среднее время и корректность ответов, безопасность, передача сложных вопросов человеку.',
        21 => 'Проверка менеджером и действующие системы.', 23 => 'Руководитель', 27 => 'Небольшой тест'];
}

function adDiagnosticNumbers(): array
{
    $limits = ['people' => [1, 100000], 'hours' => [0, 24], 'days' => [1, 31],
        'hourRate' => [0, 1000000], 'reduction' => [0, 100], 'budget' => [1, 100000000],
        'baseline' => [0, 100000000], 'target' => [0, 100000000]];
    $values = [];
    foreach ($limits as $key => [$min, $max]) {
        $values[$key] = adNumber($_POST[$key] ?? null, $min, $max, true);
    }
    $values['unit'] = adText($_POST['unit'] ?? '', 80);
    $values['direction'] = adChoice($_POST['direction'] ?? 'max', ['max', 'min']);
    return $values;
}

function adPotential(array $values): array
{
    $monthly = isset($values['people'], $values['hours'], $values['days'])
        ? $values['people'] * $values['hours'] * $values['days'] : null;
    $saved = $monthly !== null && isset($values['reduction']) ? $monthly * $values['reduction'] / 100 : null;
    return [
        'hours' => $monthly, 'saved' => $saved,
        'cost' => $monthly !== null && isset($values['hourRate']) ? $monthly * $values['hourRate'] : null,
        'value' => $saved !== null && isset($values['hourRate']) ? $saved * $values['hourRate'] : null,
    ];
}

function adDiagnosticPassport(array $state): array
{
    $a = $state['answers'];
    $process = adKnown($a[6] ?? '');
    if (in_array(5, adDiagnosticPath($a), true)) $process = adKnown($a[5] ?? '') ?: $process;
    return [
        'business' => ['industry' => $a[1] ?? 'Не указано', 'role' => $a[2] ?? '', 'activity' => $a[3] ?? '',
            'process' => $process, 'resources' => $a[13] ?? '', 'decisionMaker' => $a[23] ?? ''],
        'industry' => ['name' => $a[1] ?? 'Не указано', 'process' => $a[4] ?? '', 'context' => adIndustryContext($a[1] ?? '')],
        'problem' => adKnown($a[7] ?? '') ?: adKnown($a[5] ?? ''),
        'asIs' => adKnown($a[15] ?? '') ?: adKnown($a[9] ?? ''),
        'toBe' => adKnown($a[19] ?? '') ?: adKnown($a[20] ?? ''),
        'requirements' => adKnown($a[20] ?? ''),
        'data' => adKnown($a[17] ?? ''),
        'tools' => adKnown($a[16] ?? ''),
        'constraints' => array_values(array_filter([adKnown($a[18] ?? ''), adKnown($a[21] ?? '')])),
        'next' => adKnown($a[27] ?? ''),
        'answers' => $a,
        'estimates' => adPotential($state['values']),
        'inputs' => $state['values'],
        'hypotheses' => adDiagnosticOptions($a),
        'source' => $state['synthetic'] ? 'Демонстрационный пример A-001' : 'Ответы представителя бизнеса',
        'version' => 1,
    ];
}

function adDiagnosticOptions(array $answers): array
{
    $tool = adKnown($answers[16] ?? '');
    return [
        'Настройка процесса без ИИ' => $tool !== ''
            ? 'Сначала проверьте, достаточно ли шаблонов и правил в используемых инструментах.'
            : 'Проверьте, можно ли убрать ручную работу с помощью правил, шаблонов и существующего ПО.',
        'Помощник сотрудника' => 'Система готовит черновик. Сотрудник проверяет его до использования.',
        'Автоматизация типовых операций' => 'Ограничьте тест разрешёнными сценариями, предусмотрите передачу исключений человеку.',
    ];
}

function adDiagnosticPost(string $action): never
{
    if (in_array($action, ['ad_diag_begin', 'ad_diag_sample'], true)) {
        $sample = $action === 'ad_diag_sample';
        $_SESSION['pilotAdDiagnostic'] = [
            'id' => bin2hex(random_bytes(12)),
            'answers' => $sample ? adDiagnosticSample() : [],
            'values' => $sample ? ['people' => 5, 'hours' => 3, 'days' => 22, 'hourRate' => 500, 'reduction' => 60,
                'baseline' => 5, 'target' => 2, 'budget' => 30000, 'unit' => 'мин', 'direction' => 'max'] : [],
            'step' => $sample ? 0 : 1,
            'synthetic' => $sample,
            'confirmed' => false,
        ];
        $survey = $_SESSION['pilotAdDiagnostic'];
        db(function (array &$d) use ($survey): void {
            adEvent($d, 'diagnostic.started', $survey['id'], '1', ['synthetic' => $survey['synthetic']]);
        });
        go('diagnosis.php');
    }

    $state = &$_SESSION['pilotAdDiagnostic'];
    if (!$state || isset($state['project'])) fail('Начните новую диагностику.');
    if ($action === 'ad_diag_answer') {
        $question = adInt($_POST['question'] ?? null, 1, 27);
        if ($question !== $state['step']) fail('Откройте актуальный вопрос.');
        $previousPlan = adDiagnosticPath($state['answers']);
        $position = array_search($question, $previousPlan, true);
        $move = adChoice($_POST['move'] ?? 'next', ['next', 'back']);
        if ($move === 'back') {
            $state['step'] = $position > 0 ? $previousPlan[$position - 1] : $question;
            go('diagnosis.php');
        }
        $definition = adQuestions()[$question];
        $answer = adText($_POST['answer'] ?? '', 1800);
        if (isset($definition[1]) && $answer !== '') adChoice($answer, [...$definition[1], 'Не знаю']);
        $state['answers'][$question] = $answer;
        $plan = adDiagnosticPath($state['answers']);
        $state['step'] = $plan[array_search($question, $plan, true) + 1] ?? 0;
        $state['confirmed'] = false;
        go('diagnosis.php');
    }
    if ($action === 'ad_diag_edit') {
        $state['step'] = 1;
        $state['confirmed'] = false;
        go('diagnosis.php');
    }
    if ($state['step'] !== 0) fail('Завершите вопросы перед подтверждением задачи.');

    if ($action === 'ad_diag_details') {
        $state['values'] = adDiagnosticNumbers();
        $extra = $_POST['extra'] ?? [];
        if (!is_array($extra)) fail('Некорректные ответы.');
        foreach (array_diff(array_keys(adQuestions()), adDiagnosticPath($state['answers'])) as $question) {
            if (!array_key_exists($question, $extra)) continue;
            $value = adText($extra[$question], 1800);
            $choices = adQuestions()[$question][1] ?? null;
            if ($choices && $value !== '') adChoice($value, [...$choices, 'Не знаю']);
            $state['answers'][$question] = $value;
        }
        $state['confirmed'] = false;
        flash('Дополнения сохранены.');
        go('diagnosis.php');
    }

    $passport = adDiagnosticPassport($state);
    if ($passport['business']['process'] === '' || $passport['problem'] === '') {
        fail('Перед подтверждением опишите процесс и приведите конкретный пример проблемы.');
    }
    if ($action === 'ad_diag_confirm') {
        db(function (array &$d) use ($state): void {
            adEvent($d, 'diagnostic.completed', $state['id'], '1', [
                'industry' => $state['answers'][1] ?? null, 'synthetic' => $state['synthetic'],
            ]);
        });
        $state['confirmed'] = true;
        go('diagnosis.php');
    }
    if ($action === 'ad_diag_resume' && $state['confirmed']) {
        $state['resume'] = true;
        go(userId() ? 'diagnosis.php' : 'login.php');
    }
    if ($action !== 'ad_diag_publish' || !$state['confirmed']) fail('Сначала подтвердите описание задачи.');
    $id = db(function (array &$d) use ($state, $passport): int {
        $u = $d['users'][userId()] ?? null;
        if (!$u || $u['role'] !== 'business') fail('Опубликовать задачу может заказчик.');
        $previous = $d['pilotAd']['published'][$state['id']] ?? null;
        if ($previous) {
            if ($d['projects'][$previous]['owner'] !== $u['id']) fail('Задача уже опубликована.');
            return $previous;
        }
        $id = $d['nextProject']++;
        $n = $state['values'];
        $p = [
            'id' => $id, 'title' => $passport['business']['process'], 'industry' => adKnown($state['answers'][1] ?? '') ?: 'Не указано',
            'problem' => adKnown($state['answers'][4] ?? '') ?: $passport['problem'],
            'description' => $passport['problem'], 'unit' => $n['unit'] ?? '',
            'baseline' => $n['baseline'] ?? null, 'target' => $n['target'] ?? null, 'budget' => $n['budget'] ?? null,
            'stage' => 'new', 'owner' => $u['id'], 'executor' => null, 'date' => date('Y-m-d'),
            'pilot' => null, 'learning' => [], 'mentor' => false, 'micro' => [], 'tasks' => [], 'history' => [],
            'ad' => ['subject' => $state['id'], 'passport' => $passport, 'synthetic' => $state['synthetic']],
        ];
        logEvent($p, $u, 'Подтверждён паспорт проекта');
        $d['projects'][$id] = $p;
        $d['pilotAd']['published'][$state['id']] = $id;
        adProjectEvent($d, $p, 'project.confirmed');
        return $id;
    });
    $state = ['project' => $id];
    flash('Паспорт проекта опубликован.');
    go('match.php?id='.$id);
}

function adDiagnosticView(): void
{
    global $U, $D;
    $state = $_SESSION['pilotAdDiagnostic'] ?? null;
    head('Что можно улучшить в вашем бизнесе?');
    if (!$state || isset($state['project'])) {
        echo '<section class="sheet narrow"><p>Опишите рабочий процесс. Вы получите черновик задания, оценку трудозатрат и варианты решения.</p>';
        echo formStart('ad_diag_begin', 'diagnosis.php', null, 'plainform').adSubmit('Начать диагностику').'</form> ';
        echo formStart('ad_diag_sample', 'diagnosis.php', null, 'plainform').adSubmit('Пример A-001', 'ghost').'</form></section>';
        return;
    }
    if ($state['step'] !== 0) {
        $id = $state['step'];
        $path = adDiagnosticPath($state['answers']);
        [$label] = adQuestions()[$id];
        $options = adQuestions()[$id][1] ?? null;
        if ($id === 5) $label = 'Какую работу вы хотите улучшить? Опишите её без названия технологии.';
        if ($id === 14) $label = 'Сколько людей участвуют и сколько времени занимал последний похожий случай?';
        if ($id === 7 && adKnown($state['answers'][6] ?? '') === '') {
            $label = 'Вспомните самую трудоёмкую задачу прошлой недели. Что произошло?';
        }
        echo '<section class="sheet narrow"><p class="muted">Вопрос '.(array_search($id, $path, true) + 1).' из '.count($path).'</p>';
        if ($id === 4) echo '<p>'.e(adIndustryContext($state['answers'][1] ?? '')).'</p>';
        echo formStart('ad_diag_answer', 'diagnosis.php').hid('question', $id);
        $answer = $state['answers'][$id] ?? '';
        if ($options) {
            $options[] = 'Не знаю';
            echo adOptions($label, 'answer', array_combine($options, $options), $answer, true);
        } else {
            echo adArea($label, 'answer', $answer);
        }
        echo '<div class="actions"><button class="btn gold" name="move" value="next">Далее</button>';
        if ($id !== 1) echo '<button class="btn ghost" name="move" value="back">Назад</button>';
        echo '</div></form></section>';
        return;
    }

    $passport = adDiagnosticPassport($state);
    echo '<div class="twocol"><section class="sheet"><h2>Паспорт задания</h2>';
    if ($state['synthetic']) echo '<p class="notice">Демонстрационный пример A-001.</p>';
    foreach (['Процесс' => $passport['business']['process'], 'Конкретный случай' => $passport['problem'],
        'Как сейчас' => $passport['asIs'], 'Желаемый результат' => $passport['toBe'], 'Критерии' => $passport['requirements'],
        'Данные' => $passport['data'], 'Инструменты' => $passport['tools'], 'Ограничения' => implode('; ', $passport['constraints']),
        'Решение о внедрении' => $passport['business']['decisionMaker']] as $label => $value) {
        echo '<p><b>'.e($label).'</b><br>'.e($value !== '' ? $value : 'Уточнить').'</p>';
    }
    echo '<p class="muted">Источник: '.e($passport['source']).'</p>';
    if (!$state['confirmed']) {
        echo formStart('ad_diag_confirm', 'diagnosis.php', null, 'plainform').adSubmit('Подтвердить описание').'</form> ';
        echo formStart('ad_diag_edit', 'diagnosis.php', null, 'plainform').adSubmit('Изменить ответы', 'ghost').'</form>';
    } elseif (!$U) {
        echo formStart('ad_diag_resume', 'diagnosis.php', null, 'plainform').adSubmit('Войти для публикации').'</form>';
    } elseif ($U['role'] === 'business') {
        echo formStart('ad_diag_publish', 'diagnosis.php', null, 'plainform').adSubmit('Опубликовать и подобрать команду').'</form>';
    } else {
        echo '<p>Опубликовать задачу может заказчик.</p>';
    }
    echo '</section><section class="sheet"><h2>Варианты решения</h2>';
    foreach ($passport['hypotheses'] as $name => $detail) echo '<h3>'.e($name).'</h3><p>'.e($detail).'</p>';
    $e = $passport['estimates'];
    echo '<h2>Расчёт трудозатрат</h2>';
    if ($e['hours'] === null) {
        echo '<p>Для расчёта нужны число сотрудников, часы в день и рабочие дни.</p>';
    } else {
        echo '<p>Текущая нагрузка: <b>'.e(round($e['hours'], 2)).' ч/мес.</b>';
        if ($e['cost'] !== null) echo ' ('.money($e['cost']).' в пересчёте на трудозатраты)';
        echo '</p>';
        if ($e['saved'] !== null) echo '<p>Гипотеза: '.e(round($e['saved'], 2)).' ч/мес.'.($e['value'] !== null ? ' ('.money($e['value']).')' : '').' высвобождённого времени.</p>';
    }
    if ($state['synthetic']) {
        echo '<h2>Кандидаты из примера</h2><p>SHARK DEV (KUB-007), Искра Интеллект (KUB-008), ИНТЕГРАТ (KUB-016).</p><p class="muted">Заявленные компетенции. Доступность требует подтверждения.</p>';
    } else {
        $candidates = adCandidates($D, [
            'id' => 0, 'industry' => $passport['industry']['name'], 'title' => $passport['business']['process'],
            'problem' => $passport['industry']['process'], 'description' => $passport['problem'],
            'budget' => $state['values']['budget'] ?? null, 'ad' => ['passport' => $passport],
        ]);
        if ($candidates) {
            echo '<h2>Предварительные кандидаты</h2><ul>';
            foreach (array_slice($candidates, 0, 3) as $candidate) echo '<li>'.e($candidate['user']['company']).' ('.e($candidate['score']).' из 100)</li>';
            echo '</ul>';
        }
    }
    echo '</section></div><details class="sheet"><summary>Уточнить ответы и допущения</summary>';
    echo formStart('ad_diag_details', 'diagnosis.php');
    foreach (['people' => ['Сотрудников', 1, 100000], 'hours' => ['Часов на человека в день', 0, 24],
        'days' => ['Рабочих дней в месяц', 1, 31], 'hourRate' => ['Стоимость часа, ₽', 0, 1000000],
        'reduction' => ['Гипотеза сокращения, %', 0, 100], 'baseline' => ['Текущий KPI', 0, 100000000],
        'target' => ['Целевой KPI', 0, 100000000], 'budget' => ['Бюджет, ₽', 1, 100000000]] as $key => [$label, $min, $max]) {
        echo adNumericField($label, $key, $state['values'][$key] ?? null, $min, $max);
    }
    echo field('Единица KPI', 'unit', $state['values']['unit'] ?? '', 'text', 'maxlength="80"');
    echo adOptions('Условие приёмки', 'direction', ['max' => 'Не выше цели', 'min' => 'Не ниже цели'], $state['values']['direction'] ?? 'max');
    foreach (array_diff(array_keys(adQuestions()), adDiagnosticPath($state['answers'])) as $question) {
        $def = adQuestions()[$question];
        $value = $state['answers'][$question] ?? '';
        if (isset($def[1])) {
            $options = [...$def[1], 'Не знаю'];
            echo adOptions($def[0], 'extra['.$question.']', array_combine($options, $options), $value, true);
        } else {
            echo adArea($def[0], 'extra['.$question.']', $value);
        }
    }
    echo adSubmit('Сохранить дополнения').'</form></details>';
}

function adProjectPassportCard(array $p, array $u): void
{
    $passport = $p['ad']['passport'] ?? null;
    if (!$passport) return;
    $trial = $p['ad']['trial'] ?? null;
    $next = match (true) {
        !$p['executor'] => ['match', 'Посмотреть команды', 'Паспорт подтверждён, можно подбирать команду.'],
        !$trial => ['pilot', 'Подготовить пилот', 'Команда подобрана, согласуйте критерии и границы работы.'],
        $trial['status'] === 'approved' && !adSafetyVerified($p) =>
            ['learn', 'Открыть обучение', 'Для запуска требуется проверка плана безопасного теста.'],
        $trial['status'] === 'disputed' => ['pilot', 'Открыть спор', 'Резерв заблокирован до решения оператора.'],
        $trial['status'] === 'review' && canBusiness($p, $u) => ['pilot', 'Открыть приёмку', 'Исполнитель передал доказательства этапа.'],
        isset($p['ad']['case']['revoked']) => ['match', 'Открыть доказательства', 'Оператор отозвал подтверждение кейса.'],
        isset($p['ad']['case']) => ['pilot', 'К плану внедрения', 'Заказчик принял пилот по согласованным критериям.'],
        default => ['pilot', 'Открыть пилот', 'Следующее действие зависит от условий и состояния этапа.'],
    };
    echo '<section class="sheet"><h2>Паспорт проекта</h2><p>'.e($next[2]).'</p>'.linkbtn(adProjectUrl($next[0], $p), $next[1]);
    echo '<details><summary>Требования и исходные данные</summary><dl class="ad-facts">';
    foreach (['Сейчас' => $passport['asIs'], 'Цель' => $passport['toBe'], 'Критерии' => $passport['requirements'],
        'Данные' => $passport['data'], 'Инструменты' => $passport['tools'], 'Ограничения' => implode(', ', $passport['constraints']),
        'Источник' => $passport['source'], 'Версия' => $passport['version']] as $name => $value) {
        echo '<dt>'.e($name).'</dt><dd>'.e($value === '' ? 'Уточнить' : $value).'</dd>';
    }
    echo '</dl></details></section>';
}
