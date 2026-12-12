"""Explicit offline questionnaire. Never send these transcripts to the model."""

from app.schemas import AIResponse, Passport

STEPS = [
    ("process", "Процесс", "Какой рабочий процесс вы хотите улучшить?"),
    ("pain", "Проблема", "Вспомните последний случай, когда что-то пошло не так. Что случилось?"),
    ("scale", "Масштаб", "Кто выполняет эту работу и сколько времени она занимает?"),
    ("impact", "Последствия", "Как эта проблема влияет на клиентов или расходы компании?"),
    ("goal", "Цель", "Какого результата вы хотите добиться?"),
    ("kpi", "Проверка результата", "По какому показателю вы сравните результат до и после?"),
    ("data", "Данные", "Какие данные и инструменты уже есть?"),
    ("constraints", "Ограничения", "Какие ограничения по срокам, бюджету или доступу важно учесть?"),
    ("decision_process", "Решение", "Кто принимает решение о внедрении и по каким критериям?"),
]


def answer(draft, text):
    missing = next((item for item in STEPS if not draft.get(item[0])), None)
    if text.strip().casefold() == "/готово" or not missing:
        sections = ["Черновик ТЗ по вашим ответам"]
        for field, title, _ in STEPS:
            value = draft.get(field)
            if isinstance(value, list):
                value = "\n".join(value)
            sections.append(f"{title}: {value or 'уточнить'}")
        if text.strip().casefold() != "/готово":
            sections.append("Дополнение: " + text)
        return AIResponse(reply="\n\n".join(sections)[:12000])
    field = missing[0]
    value = [text] if field == "kpi" else text
    question = next((q for key, _, q in STEPS if key != field and not draft.get(key)), None)
    return AIResponse(
        reply=question or "Ответы собраны. Нажмите «Составить ТЗ» для проверки.",
        passport=Passport(**{field: value}),
    )
