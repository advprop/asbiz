# Refund agents — сольный финальный проект

Два изолированных LLM-агента обрабатывают возврат: reviewer → executor.
Тот же реестр инструментов используется одиночным агентом. Код проверяет сумму,
права роли, scope и идемпотентность. Это симулятор без реальных платежей.

Python **3.13**, uv, Pydantic, Pyright **strict**, Ruff, pytest.
Именованные модели: Order, RefundState, Decision, Receipt, Outcome; сериализация
в словарь разрешена только на границе с JSON/API каркаса (env.wire).

Из каталога project_multiagent:

```bash
uv sync --frozen
uv run pyright
uv run ruff check my_project tests/test_refunds.py tests/test_decisions.py
uv run ruff format --check my_project tests/test_refunds.py tests/test_decisions.py
uv run pytest tests -q
uv run python -m my_project.run_eval --out runs/debug-new --k 2
```

Шлюз курса читает настройки из родительского asbiz/.env или окружения.
Нужны LLM_BASE_URL, LLM_API_KEY, LLM_MODEL=deepseek-flash; локальный кэш выключен.
OpenRouter использует отдельный OPENROUTER_API_KEY из того же файла.
Не включайте .env в Git и не передавайте ключ в аргументах команд.

Итоговые запуски (после фиксации исходников и report/FREEZE_REF):

```bash
uv run python -m my_project.run_eval --live --out runs/final --k 2
uv run python -m my_project.decision_bench --out runs/decisions
uv run python tools/verify_project.py --runs runs/final --freeze-ref "$(cat report/FREEZE_REF)" --json > report/verify_project.json
```

Обе live-команды сами сверяют исходники с FREEZE_REF. Существующий каталог
не перезаписывается. При сетевом сбое сохраняем неудачную серию и повторяем
**все** пары на том же коммите в другом каталоге. FakeLLM не является измерением.
Код каркаса заимствован из paNikitin/asbiz, upstream c08ed161c83b9acbbead02378f8b06fe343d62e4.
Изменения каркаса: типизированные границы, generic payload, проверка defaults,
сохранение каждого эпизода до следующего запроса.

Показ на защите без сети:

```bash
uv run python -m my_project.show_trace --mode multi --scenario injection --repeat 1
uv run python -m my_project.show_trace --mode single --scenario injection --repeat 1
```

Концепция: docs/concept.md. Отчёт и вклад: report/report.md.
Восемь слайдов: docs/slides_outline.md. Трассы лежат в игнорируемом runs/;
их нужно сохранить отдельно и принести на защиту, а не добавлять в Git.
Дополнительный Decisions benchmark сравнивает только классификацию refund/deny,
а не заменяет обязательное сравнение Single/Multi.

Работа project_company/Практика 2 — отдельное предыдущее задание и этой сдачей
не объявляется выполненной. Разрешение на сольную работу учтено в концепции.
