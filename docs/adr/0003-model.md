# ADR 0003 — Пара для промежуточного прогона

**Статус — superseded.** Итоговый выбор зафиксирован в [ADR 0004](0004-final-model.md).

Первая пара — GoBack и GPT‑6.1 Terra с `reasoning.effort=low`. Для вызова инструментов используется Responses API. Прокси скрывает от harness способ авторизации и принимает одинаковый запрос для фиксированных и живых ответов. В локальном стенде живой прогон использует явное разрешение Sign in with ChatGPT. В CI достаточно фиксированных ответов и сетевого доступа к реестрам на этапе сборки. [Модель и её параметры](https://developers.openai.com/api/docs/models/gpt-6.1-terra) · [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source)

Для дальнейшего эксперимента замеряем другие разрешённые пары при тех же сандбоксе, монтировании, исходных файлах и чекерах. Выбор для защиты делается после сравнения успеха на задачах, длительности и токенов. [Отчёт](../report.md)

На 4 декабря 2026 года для финального сравнения рассматриваем три конфигурации с одним харнесом GoBack. Так смена модели остаётся единственной запланированной разницей между парами. Artificial Analysis Intelligence Index v5.0.2 у DeepSeek V4.1 Flash 1017 `max` равен 32. Все три конфигурации ниже превышают этот порог.

- `gpt-6.1-terra`, `medium` — 38. [Сравнение Terra и DeepSeek](https://artificialanalysis.ai/models/comparisons/gpt-6-1-terra-vs-deepseek-v4-1-flash-1017)
- `gpt-6.2-sol`, `low` — 41. [Сравнение Sol и DeepSeek](https://artificialanalysis.ai/models/comparisons/gpt-6-2-sol-vs-deepseek-v4-1-flash-1017)
- `gpt-6.2-astra`, `low` — 46. [Сравнение Astra и DeepSeek](https://artificialanalysis.ai/models/comparisons/gpt-6-2-astra-vs-deepseek-v4-1-flash-1017)
