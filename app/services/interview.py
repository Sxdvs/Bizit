"""Server-owned interview plan: three topics, at most one clarification."""
import re

from app.services.assessment import passport_gaps

LIMIT = 4
TOPICS = (
    ('process', (('industry', 'сферу бизнеса'), ('process', 'один типичный рабочий процесс и его участников'),
                 ('pain', 'где возникает потеря времени или качества'))),
    ('outcome', (('goal', 'какой результат нужен'), ('metrics', 'показатель и порог успеха'),
                 ('baseline', 'текущий замер и его источник'), ('decision_process', 'кто проверит результат'))),
    ('scope', (('data', 'какие материалы доступны'), ('constraints', 'ограничения доступа, передачи и изменения данных'),
               ('budget_rub', 'бюджет работы исполнителя отдельно от расходов на сервисы и рекламу'),
               ('deadline_days', 'срок первого результата'))),
)


def known(passport, field):
    if field in passport.get('unknown_fields', []):
        return True  # Explicitly unknown: do not ask for it again.
    if field == 'metrics':
        return bool(passport.get('metrics') or passport.get('kpi'))
    value = passport.get(field)
    return value is not None and value not in ('', [], 'unknown')


def explain(reply):
    statements = [part.strip() for part in re.split(r'(?<=[.!?])\s+|\n+', reply.strip()) if '?' not in part]
    return ' '.join(statements) or 'Изменения можно проверить в паспорте задачи.'


def advance(passport, conflicts, previous, reply, *, user_question=False, clarification=None):
    asked = list(previous.get('asked', []))
    state = {**previous}
    gaps = passport_gaps(passport)
    if user_question:
        return state, explain(reply), False
    if not state.get('outcome') and len(asked) < LIMIT:
        def ask(topic, question):
            state['asked'] = [*asked, topic]
            state['questions'] = [*state.get('questions', []), question]
            return state, question, False

        for topic, fields in TOPICS:
            missing = [label for field, label in fields if not known(passport, field)]
            if missing and topic not in asked:
                prefix = 'Как сейчас устроена работа: ' if topic == 'process' else 'Можете уточнить: '
                return ask(topic, prefix + '; '.join(missing) + '? Если не знаете, так и скажите.')
        # The model may suggest a precise, material detail, but never controls the count.
        if 'clarification' not in asked:
            if clarification and clarification.field not in passport.get('unknown_fields', []) \
                    and (not known(passport, clarification.field) or clarification.field in ('data','constraints','requirements','other')) \
                    and clarification.question not in state.get('questions', []):
                return ask('clarification', clarification.question)
            if not known(passport, 'skills'):
                return ask('clarification', 'С какой системой или обязательной компетенцией должен работать исполнитель?')
            if not known(passport, 'metrics') and 'outcome' not in asked:
                return ask('clarification', 'Какой измеримый показатель поможет проверить результат пилота?')
    outcome = 'review' if gaps or conflicts else 'ready'
    if state.get('outcome') != outcome:
        state['outcome'] = outcome
        if outcome == 'ready':
            return state, 'Черновик паспорта задачи готов. Проверьте факты, выберите гипотезу и явно подтвердите эту редакцию.', True
        missing_text = ' Для подтверждения осталось заполнить: ' + ', '.join(gaps) + '.' if gaps else ''
        conflict_text = ' Проверьте расхождения в паспорте.' if conflicts else ''
        return state, 'Черновик собран из доступных сведений.' + missing_text + conflict_text + ' Дополните паспорт в чате или в форме.', True
    return state, explain(reply), False
