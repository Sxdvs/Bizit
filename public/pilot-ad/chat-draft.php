<?php
declare(strict_types=1);

if (!defined('PILOT_AD')) { http_response_code(404); exit; }

function chatDraftId(array $chat): string
{
    return substr(hash('sha256', 'custdev:'.$chat['id']), 0, 24);
}

function chatDraft(array $chat): array
{
    $p = $chat['passport'];
    if (empty($chat['specification']['text'])) chatError(422, 'Сначала составьте ТЗ в чате.');
    $criteria = $p['kpi'] ?? [];
    foreach ($p['requirements'] ?? [] as $item) {
        $criteria[] = $item['title'].(!empty($item['acceptance']) ? ' — '.$item['acceptance'] : '');
    }
    foreach ($p['metrics'] ?? [] as $metric) {
        $criteria[] = $metric['name'].': '.($metric['baseline'] ?? '?').' → '.($metric['target'] ?? '?').' '.($metric['unit'] ?? '');
    }
    $answers = [6 => $p['process'] ?? '', 7 => $p['pain'] ?? '', 12 => $p['impact'] ?? '',
        13 => $p['scale'] ?? '', 15 => $p['baseline'] ?? '', 17 => $p['data'] ?? '',
        18 => $p['constraints'] ?? '', 19 => $p['goal'] ?? '', 20 => implode("\n", $criteria)];
    if (!empty($p['industry'])) {
        $answers[1] = in_array($p['industry'], adIndustries(), true) ? $p['industry'] : 'Другое';
        if ($answers[1] === 'Другое') $answers[3] = $p['industry'];
    }
    if (isset($p['deadline_days'])) $answers[22] = $p['deadline_days'].' дн.';
    if (!empty($p['decision_process'])) {
        $answers[23] = in_array($p['decision_process'], adQuestions()[23][1], true) ? $p['decision_process'] : 'Другое';
        $answers[18] .= "\nРешение о внедрении: ".$p['decision_process'];
    }
    $values = array_fill_keys(['people','hours','days','hourRate','reduction','budget','baseline','target'], null);
    $metric = $p['metrics'][0] ?? [];
    $values['unit'] = chatExcerpt($metric['unit'] ?? '', 80);
    $values['direction'] = ($metric['operator'] ?? '') === 'gte' ? 'min' : 'max';
    foreach (['baseline', 'target'] as $name) {
        if (isset($metric[$name]) && $metric[$name] >= 0 && $metric[$name] <= 100000000
            && in_array($metric['operator'], ['lte', 'gte'], true)) $values[$name] = (float)$metric[$name];
    }
    if (isset($p['budget_rub'])) {
        $answers[26] = $p['budget_rub'].' ₽';
        if ($p['budget_rub'] >= 1 && $p['budget_rub'] <= 100000000) $values['budget'] = (float)$p['budget_rub'];
    }
    foreach ($answers as $key => $answer) $answers[$key] = chatExcerpt(trim($answer), 1800);
    $answers = array_filter($answers, fn($v) => $v !== '');
    ksort($answers);
    // One dialogue corresponds to one publication, even after a repeated import.
    $id = chatDraftId($chat);
    db(function (&$d) use ($id) {
        adEvent($d, 'diagnostic.started', $id, '1', ['synthetic' => false]);
    });
    return ['id' => $id, 'answers' => $answers, 'values' => $values, 'step' => 0,
        'confirmed' => false, 'synthetic' => false, 'specification' => $chat['specification'] + ['fromChat' => true]];
}

function chatExcerpt(string $value, int $length): string
{
    preg_match('/^.{0,'.$length.'}/us', $value, $match);
    return $match[0] ?? '';
}
