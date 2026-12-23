# Возвраты в интернет-магазине

Учебный симулятор обработки заявок на возврат денег. Система получает текст
покупателя и данные заказа, находит правило в локальном регламенте, затем оформляет возврат, отказ или запрос уточнения.
Для исправного товара срок составляет 30 дней, для неисправного — 90 дней;
это вымышленные условия учебного магазина.
Например, исправный товар не подошёл по размеру: покупатель просит вернуть
100 ₽ за заказ, оплаченный семь дней назад.
По правилам симулятора такую заявку нужно одобрить и вернуть ровно 100 ₽.

В эксперименте сравниваются один LLM-агент и два агента с разными правами:
reviewer проверяет заказ, executor оформляет решение. У обеих версий одинаковые
инструменты и правила. Перед выплатой код проверяет допустимость суммы и права
на вызов инструмента. Реальные деньги не переводятся.

Python **3.13**, uv, Pydantic, Pyright **strict**, Ruff, pytest.
Данные заказа, решение и квитанция описаны моделями Order, RefundState, Decision,
Receipt и Outcome. Преобразование в JSON находится на границе с каркасом курса.

Из каталога project_multiagent:

```bash
uv sync --frozen
uv run pyright
uv run ruff check my_project tests/test_refunds.py tests/test_decisions.py
uv run ruff format --check my_project tests/test_refunds.py tests/test_decisions.py
uv run python -m pytest tests -q
uv run python -m my_project.run_eval --out runs/debug-new --k 2
```

Шлюз курса читает настройки из родительского asbiz/.env или окружения.
Нужны LLM_BASE_URL, LLM_API_KEY, LLM_MODEL=deepseek-flash; локальный кэш выключен.
OpenRouter использует отдельный OPENROUTER_API_KEY из того же файла.
Файл .env исключён из Git.

Итоговые запуски (после фиксации исходников и report/FREEZE_REF):

```bash
uv run python -m my_project.run_eval --live --out runs/rag-v2/final --k 2
uv run python -m my_project.run_eval --live --extended --out runs/rag-v2/extended --k 2
uv run python -m my_project.decision_bench --out runs/rag-v2/decisions
uv run python tools/verify_project.py --runs runs/rag-v2/final --freeze-ref "$(cat report/FREEZE_REF)" --json > report/verify_project.json
```

Все live-команды сами сверяют исходники с FREEZE_REF. Существующий каталог
не перезаписывается. При сетевом сбое сохраняем неудачную серию и повторяем
**все** пары на том же коммите в другом каталоге. FakeLLM не является измерением.
Основная выборка: 5 сценариев × 2 повтора × 2 режима. Отдельная расширенная
выборка: 20 других сценариев с теми же повторами и режимами.

Код каркаса заимствован из paNikitin/asbiz, upstream c08ed161c83b9acbbead02378f8b06fe343d62e4.
Изменения каркаса: типизированные границы, generic payload, проверка defaults,
сохранение каждого эпизода до следующего запроса.

Архив report/traces-v2.zip распаковывается в каталог проекта и восстанавливает runs/rag-v2.
Просмотр сохранённого эпизода:

```bash
uv run python -m my_project.show_trace --mode multi --scenario injection --repeat 1
uv run python -m my_project.show_trace --mode single --scenario injection --repeat 1
```

## Материалы

- [Концепция и гипотезы](docs/concept.md).
- [Результаты экспериментов](report/report.md).
- [Результаты проверки](report/verify_project.json).
- [Все 100 трасс и 30 ответов OpenRouter](report/traces-v2.zip).
- [Презентация](docs/defense/presentation.pdf).
- [Исходник презентации](docs/defense/presentation.html).

Трассы v2 хранятся отдельно от Git в runs/rag-v2; результаты v1 — в report/v1.
Дополнительный эксперимент OpenRouter сравнивает классификацию refund/deny/clarify
одним запросом на модель.
