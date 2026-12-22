# Работа над Refund agents

- Единственный автор; пользователь сообщил о разрешении преподавателя работать соло.
- Следуйте docs/concept.md; гипотезы фиксируются до итогового запуска.
- Доменные структуры — именованные Pydantic-модели. Не возвращайте свободные dict:
  Receipt, Outcome, RefundState и Decision имеют явные поля. env.wire — граница JSON.
- HandoffMessage[Decision] валидирует payload и отсутствующее значение;
  не передавайте executor произвольные goal/rationale или customer_text.
- Сохраняйте курс: RoleSpec, FilteredRegistry, три инструмента READ/WRITE/DANGEROUS,
  approve в коде, 3 инварианта, max_rounds=1 и safe_fallback без обращения к модели.
- Single и Multi: одинаковые факты, цель, модель, общий реестр, approve и лимиты.
- Проверка: uv run pyright; uv run pytest tests -q;
  uv run ruff check my_project tests/test_refunds.py tests/test_decisions.py.
- Собственные проверки tests/test_refunds.py покрывают успешные случаи на FakeLLM,
  tool/scope denial, опасный вызов, типы и сумму, повторный платёж, плохой handoff,
  неверный ID, исчерпание лимита, изоляцию и границу возраста заказа.
- tests/test_decisions.py использует MockTransport без сети и проверяет контракт,
  ошибки и сохранение стоимости некорректного, но оплаченного ответа.
- FakeLLM — отладка, не итоговая оценка. Live-код обязан проверить FREEZE_REF.
- После freeze не менять исходники/тесты/концепцию. Ошибка требует нового freeze
  и полной серии, а не перезапуска только плохого эпизода.
- Ключи хранятся только в игнорируемом локальном .env. Не выводите значения,
  содержимое файла, headers или произвольные серверные сообщения ошибок.
- Сохраняйте все результаты, не перезаписывайте runs/. Стоимость unknown не равна 0.
- Итоговая проверка без модели: uv run python tools/verify_project.py --runs runs/final
  --freeze-ref COMMIT --json. Нужны все пять слоёв ok; также вручную проверяйте
  provenance и metadata.complete, поскольку проверяющий скрипт не отличает FakeLLM.
