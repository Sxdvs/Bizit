"""Server-owned interview plan for customer diagnostics."""

import re

from app.services.assessment import passport_gaps

LIMIT = 5
TOPICS = {
    'process': 'Как сейчас устроена работа, которую вы хотите улучшить? Опишите один пример: чем занимается бизнес, кто выполняет работу и где возникает проблема.',
    'outcome': 'Какой результат покажет, что задача решена? Если можете, назовите текущий показатель, цель и где вы их проверяете.',
    'skills': 'Что исполнитель обязательно должен уметь или с какой системой работать? Например, собирать отчёты в 1С или настраивать рекламу.',
    'budget': 'Какой бюджет вы готовы заложить на работу исполнителя по пилоту? Расходы на рекламу или сервисы укажите отдельно. Если сумма ещё не согласована, так и напишите.',
    'deadline': 'К какому сроку нужен первый проверяемый результат? Если жёсткого срока нет, так и напишите.',
}


def explain(reply):
    statements = [part.strip() for part in re.split(r'(?<=[.!?])\s+|\n+', reply.strip()) if '?' not in part]
    return ' '.join(statements) or 'Изменения можно проверить в паспорте задачи.'


def advance(passport, conflicts, previous, reply, *, user_question=False, require_hypothesis=False):
    asked = previous.get('asked', [])
    state = {**previous}
    gaps = passport_gaps(passport, require_hypothesis=require_hypothesis)
    if gaps == ['выбор гипотезы'] and not conflicts and not user_question:
        if state.get('outcome') != 'choose_hypothesis':
            state['outcome'] = 'choose_hypothesis'
            return state, 'Сравните проверяемые гипотезы в паспорте и выберите основу ТЗ.', True
        return state, explain(reply), False
    if not gaps and not conflicts:
        if state.get('outcome') != 'ready':
            state['outcome'] = 'ready'
            return state, 'Черновик паспорта задачи готов. Проверьте его и нажмите «Подтвердить задачу», если всё верно.', True
    elif user_question:
        return state, explain(reply), False
    elif not state.get('outcome') and len(asked) < LIMIT:
        missing = {
            'process': any(not (passport.get(key) or '').strip() for key in ('industry', 'process', 'pain')),
            'outcome': not passport.get('goal') or any(gap.startswith('KPI') for gap in gaps),
            'skills': not passport.get('skills') or any(gap.startswith('критерий') for gap in gaps),
            'budget': passport.get('budget_rub') is None,
            'deadline': passport.get('deadline_days') is None,
        }
        for topic, question in TOPICS.items():
            if missing[topic] and topic not in asked:
                state['asked'] = [*asked, topic]
                return state, question, False
    if gaps or conflicts:
        if state.get('outcome') != 'review':
            state['outcome'] = 'review'
            missing_text = ' Для подтверждения осталось заполнить: ' + ', '.join(gaps) + '.' if gaps else ''
            conflict_text = ' Проверьте расхождения в паспорте.' if conflicts else ''
            intro = 'Черновик собран из доступных сведений.' if passport else 'Для черновика пока недостаточно сведений.'
            return state, intro + missing_text + conflict_text + ' Дополните паспорт в чате или в форме.', True
    return state, explain(reply), False


QUICK_TOPICS = {
    'process': 'Чем занимается ваш бизнес и что в работе хочется улучшить?',
    'outcome': 'Какой результат вы хотите получить?',
    'budget': 'Какой бюджет готовы выделить? Можно указать примерную сумму.',
    'deadline': 'Когда нужен первый результат?',
    'constraints': 'Есть ли программы, документы или особенности работы, которые важно учесть?',
}

ORDER_QUESTIONS = {
    'process': 'О какой работе идёт речь?',
    'pain': 'Что в этой работе сейчас мешает?',
    'goal': 'Какой результат вы хотите получить?',
}


def order_ready(passport):
    return all((passport.get(key) or '').strip() for key in ORDER_QUESTIONS)


def order_advance(passport, previous, question, reply, *, user_question=False):
    if order_ready(passport):
        state = {**previous, 'outcome': 'recommendation'}
        state.pop('next_field', None)
        if previous.get('outcome') != 'recommendation':
            return state, 'Я собрал заказ. Проверьте, как я понял задачу.', True
        return state, explain(reply) if user_question else 'Заказ обновлён. Проверьте детали.', False
    key = next(key for key in ORDER_QUESTIONS if not (passport.get(key) or '').strip())
    state = {**previous, 'outcome': 'questions', 'next_field': key}
    question = (question or '').strip()
    if not (0 < len(question) <= 100 and re.fullmatch(r'[^.!?\r\n]+\?', question)):
        question = ORDER_QUESTIONS[key]
    return state, question, False


def quick_advance(passport, previous, reply, *, user_question=False):
    """Never ask a sixth question; unknown is acceptable for a recommendation."""
    state = {**previous}
    asked = list(dict.fromkeys(state.get('asked', [])))[:LIMIT]
    state['asked'] = asked
    if state.get('outcome') == 'recommendation':
        return state, 'Рекомендация обновлена с учётом вашего сообщения.', False
    missing = {
        'process': not all(passport.get(k) for k in ('industry', 'process', 'pain')),
        'outcome': not passport.get('goal'),
        'budget': passport.get('budget_rub') is None,
        'deadline': passport.get('deadline_days') is None,
        'constraints': not (passport.get('constraints') or passport.get('data')),
    }
    if user_question and asked and len(asked) < LIMIT and any(missing[t] and t not in asked for t in QUICK_TOPICS):
        return state, explain(reply), False
    for topic, question in QUICK_TOPICS.items():
        if len(asked) < LIMIT and missing[topic] and topic not in asked:
            state['asked'] = [*asked, topic]
            return state, question, False
    state['outcome'] = 'recommendation'
    return state, 'Вот что может подойти вашему бизнесу.', True
