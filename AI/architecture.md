# Архитектура biome-mcp

Библиотека предоставляет Python-компоненты для авторов MCP-серверов и CLI. Приложение регистрирует инструменты, соединяется со своим движком или браузером и определяет, какие действия разрешены. Минимальный исполнимый клиент и сервер приведены в [README](../README.md).

## Карта исходников

| Слой | Контракт и реализация |
|---|---|
| Модель команды | [CommandDescriptor](../src/biome_mcp/models/descriptor.py) хранит типы параметров, эффект и требования. [CommandResult](../src/biome_mcp/models/result.py) возвращает статус, текст, дополнительные данные, подсказку и ссылки на ресурсы. |
| Проверка | [run_guards](../src/biome_mcp/guards.py) применяет выбранные адаптером проверки схемы, пространства имён и возможностей. |
| MCP | [CompactMCP](../src/biome_mcp/mcp/compose.py) применяет трансформации схем, [AgentMCP](../src/biome_mcp/mcp/agent_surface.py) предоставляет профили выдачи и вызова. Транспорт MCP обслуживает FastMCP. |
| CLI | [BiomeCLI](../src/biome_mcp/cli/app.py) принимает ToolProvider. Регистрация серверного режима и подключение приложения принадлежат адаптеру. |
| Пакетное исполнение | [Парсер](../src/biome_mcp/batch/parser.py) создаёт документ из строк, [исполнитель](../src/biome_mcp/batch/executor.py) разрешает ссылки на результаты шагов и вызывает переданный обработчик. |
| Соединение с приложением | [transport](../src/biome_mcp/transport) содержит framing, heartbeat, повторные соединения и журнал запросов. Политики и разбор ответа редактора выбирает адаптер. |
| Генерация | Корневой [biome.project](../biome.project) указывает версии и цели для политик, моделей и деклараций модулей. Список выполняемых и частично поддержанных проверок приведён в [dsl/README.md](../dsl/README.md). |

## Как общий CLI сообщает исход операции

В generic CLI обработчики `call` и `batch` возвращают код процесса по типизированному `CommandResult.status`. Статус OK даёт 0. Для некорректных аргументов код равен 3, для таймаута — 5, для отмены — 130. При failed и unknown учитывается код ошибки провайдера, в том числе 6 для потери связи. У незавершённого запроса ввода и ошибки без специального кода результат 1. Полнота текстового представления учитывается отдельно. Адаптер отвечает за проверку обязательного доказательства до возврата OK. Успешное чтение статуса фоновой задачи сообщает об успехе самого чтения. В ответе FastMCP с запросом ввода CLI показывает публичные идентификаторы и методы. Для продолжения используйте MCP-клиент. Состояние продолжения принадлежит протокольному транспорту.

`batch` выводит результат каждой команды в порядке входа и сохраняет первый ненулевой код для всего процесса. Для зависимых действий сначала проверяйте результат и извлекайте фактический идентификатор. Клиентский Code Mode подходит, когда внутри одного обращения хоста нужно дочитать и проверить квитанцию. В стоимость такого маршрута входят аргументы, внутренние MCP-вызовы и получение всех обязательных доказательств.

`call TOOL --follow INTERVAL` допускает опрос инструмента с объявленным эффектом read. Лимит опросов включает неудачные попытки. После отмены, таймаута, неизвестной доставки или запроса ввода автоматический повтор прекращается. Ограниченная успешная выборка по `--max-polls` завершает наблюдение. Для получения вердикта самой задачи адаптер проверяет её lifecycle и доказательства.

Для офлайн-инструкции можно импортировать `BatchSkill` и `DEFAULT_BATCH_SKILL` из `biome_mcp.mcp.skills` без запуска MCP. При настройке сервера `register_skills` публикует канонический текст через native Skill, prompt и resource. При оценке новой инструкции проверяйте правильность результата с первой попытки, включая полноту квитанций и число запусков, которое потребовалось пользователю.

## Facts Injection Pattern

The `biome-game-engine-core-mcp` repository owns editor-domain rules shared
across engines. Its Python package is `biome-editor-core`. For example,
`dsl/contracts.biome` specifies the empty-console sentinel and requires
reference validation to count missing references. Put the shared decision and independent examples in the
game-engine core. Each engine adapter supplies native facts and applies changes
through its editor API. Adapters implementing these interfaces require the
package at install time and inherit from its actual classes.

`biome-mcp` owns reusable MCP and CLI behavior such as dispatch, response
budgets, and transport retries. A rule shared with a browser client can belong
here. When moving a game rule to the core, identify the consumers, run the same
examples through them, and count the places that need an edit when the rule
changes. Compile DSL locally and verify generated artifacts against the source.

See [transport retry](../src/biome_mcp/transport/retry.py) and the [generated circuit breaker policy](../src/biome_mcp/decisions/circuit_breaker_policy.py) for the framework behavior. The [editor contract library](https://github.com/german-krasnikov/biome-game-engine-core-mcp) owns shared rules about scene objects, compilation and verification.

## MCP roadmap и FastMCP • 4 декабря 2026

В `5d6eea5` появились prompts и ресурс каталога, в `33620b0` — компактная подсказка и валидация аргументов. Обзор `5077461` предшествует `d6c8112`, который добавил четырёхинструментный профиль `AgentMCP` и аудит по stdio. Именно этот профиль используют Cocos и libGDX.

Выпущенная ревизия протокола — **2026-07-28**. Августовский обзор подводит итоги этой ревизии, включая `server/discover` и перенос Tasks в расширение. Официальная карта от 16 ноября указывает **30 марта 2027** как плановую дату следующего релиза. [Обзор изменений](https://blog.modelcontextprotocol.io/posts/mcp-roadmap/) · [Текущая дорожная карта](https://modelcontextprotocol.io/development/roadmap)

С версии **biome-mcp 0.2.0** обычная установка закрепляет `fastmcp==4.2.6`. `CompactMCP` наследует `fastmcp.FastMCP`, а `AgentMCP` добавляет компактную выдачу. Профиль выбирается в момент запуска. Прямые вызовы, сериализация, расширения и транспорты обслуживаются одним сервером. Для встроенных типов протокола используется пакет MCP, который устанавливает FastMCP. [FastMCP 4.2.6](https://github.com/PrefectHQ/fastmcp/releases/tag/v4.2.6)

Версию серверного backend для конкретного адаптера смотрите в его манифесте и lock-файле. Далее приведены измерения на указанных адаптерах и ревизиях.

| Направление MCP | Что предоставляет FastMCP | Что использует Biome и что ещё предстоит |
|---|---|---|
| Агентные сообщения | Прогресс запроса, фоновые Tasks с `fastmcp[tasks]` и `TasksExtension`. Экспериментальный пакет Events поддерживает опрос и поток событий. [Tasks](https://gofastmcp.com/docs/servers/tasks) · [Events](https://gofastmcp.com/docs/servers/events) | Для обычного batch адаптер передаёт `RequestProgressReporter(ctx.report_progress)` в `BatchExecutor(on_progress=...)`. Хранилище фоновых заданий, отмена и возобновление после рестарта остаются задачей конкретного адаптера. Доставка webhook пока отсутствует и в FastMCP. |
| HTTP и кэширование | Согласование версии, транспорт без сессии и клиентское кэширование по TTL. [FastMCP 4](https://gofastmcp.com/docs/getting-started/whats-new) | FastMCP обслуживает stdio и Streamable HTTP. Проверены современный и handshake-клиент, а также `ttlMs/cacheScope` в современном листинге. HTTP поверх stdio и стандартный валидатор для `tools/call` остаются в roadmap. |
| Identity и делегирование | OAuth-провайдеры и обмен подписанного утверждения IdP на токен с ограниченными правами. [Enterprise identity](https://gofastmcp.com/docs/getting-started/whats-new#enterprise-identity) | Для локальных движков действуют проверки эффекта и guard-политики. Для общего HTTP-сервера адаптеру нужны IdP, привязка движка к пользователю и тесты изоляции. |
| Примитивы и discovery | Поисковые трансформации дают поиск по каталогу и вызов по имени. [Tool Search](https://gofastmcp.com/docs/servers/transforms/tool-search) | В профиле Biome четыре инструмента сохраняют раздельный вызов чтения и записи. Типизированный результат доступен при прямом вызове. Ресурсные ссылки, медиа и аннотации сохраняются при компактном вызове. Формат будущего стандарта progressive discovery ещё обсуждается. |
| SDK и расширения | Провайдер навыков публикует манифест и обычные ресурсы. [Skills](https://gofastmcp.com/docs/servers/skills) | `register_skills` публикует исполняемую инструкцию адаптера через `SkillCatalogProvider`. Эти же инструкции доступны через CLI `skills`, prompt и отдельный Markdown-ресурс. Тесты проверяют согласование расширения, получение навыка, каталога и подсказки через клиент. |

### KPI, измерения и критерии приёмки

#### Практики официального руководства MCP

| Возможность | Контракт общего сервера | Что проверить |
|---|---|---|
| Поиск с постепенным раскрытием | Хост выбирает, какие схемы показать модели. Прямой профиль предоставляет типизированный каталог. В компактном профиле `discover_tools` находит имя, а `tool_help` показывает краткую сигнатуру. Вызов `tool_help(tool="…", full=true)` возвращает JSON-дескриптор выбранного инструмента в текстовом блоке. Дескриптор берётся из доступного модели каталога FastMCP для согласованной версии протокола. | Стоимость первоначального каталога и одной выбранной карточки; сохранность обязательных полей, enum и вложенных ограничений; первый предметный вызов с правильными аргументами. [Client Best Practices](https://modelcontextprotocol.io/docs/2026-07-28/develop/clients/client-best-practices#progressive-tool-discovery) |
| Программные вызовы | Клиент может соединять прямые MCP-инструменты через типизированные данные в песочнице хоста. FastMCP 4.2.6 предоставляет экспериментальный `CodeModeClient`. Для инструмента с объявленной `outputSchema` сервер возвращает соответствующий `structuredContent`. Тест прямого клиента валидирует ответ по этой схеме. Тест `CodeModeClient` передаёт полученное значение во второй инструмент и проверяет остановку цепочки при ошибке первого. [Интеграционные тесты](../tests/mcp/test_code_mode.py) | Сравнить прямые вызовы, применимый batch и клиентскую композицию на одной задаче. Отдельно учесть размеры скрипта, промежуточных результатов, показанных модели, финального вывода и число реально дошедших до сервера вызовов. Успех подтверждает независимая проверка данных. [Программные вызовы](https://modelcontextprotocol.io/docs/2026-07-28/develop/clients/client-best-practices#execution-architecture) · [Схемы результата](https://modelcontextprotocol.io/specification/2026-07-28/server/tools#output-schema) · [FastMCP 4.2.6](https://github.com/PrefectHQ/fastmcp/releases/tag/v4.2.6) |
| Кэш каталога и навыки | Стабильный порядок дескрипторов помогает хосту переиспользовать схемы. Для каталогов с TTL и поддержкой подписок изменение списка требует обновления у клиента. Навык доступен по запросу через расширение Skills либо как ресурс или prompt. | При включённом клиентском кэше повтор того же запроса в пределах TTL экономит RPC. После уведомления клиент получает новый каталог. На клиенте с поддерживаемым каналом выполнить пример из полученного навыка. [Кэширование](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching) · [Расширение Skills](https://modelcontextprotocol.io/extensions/skills/overview) |

#### Общие KPI фреймворка

Единица сравнения — пользовательская задача с одинаковым начальным состоянием, бюджетом попыток и независимой проверкой результата. Адаптер предоставляет фикстуру и проверку состояния. Роли операций (поиск, справка, чтение, изменение, проверка) одинаковы для всех адаптеров. Допустимые способы решения задаются условиями задачи до прогона.

| Показатель | Как измерять |
|---|---|
| Доля подтверждённых задач | Число задач, прошедших независимую проверку, делить на число начатых задач. Таймауты и ошибки остаются в знаменателе. Для записи проверять цель и побочные изменения. Рядом показывать долю успехов с первой попытки. |
| Токены на подтверждённую задачу | Сумму входа и выхода модели по всем попыткам группы делить на число подтверждённых задач. Поиск, получение навыка, справка и повторы входят в расход. Указывать долю попыток с полным usage и отдельно категории кэша по правилам провайдера. При неполном учёте или нуле успехов результат не определён. |
| Сквозное время задачи | От передачи задания хосту до независимой проверки или окончательного отказа, включая повторы. Показывать медиану, p95, размер выборки и таймауты. При малой выборке публиковать наблюдения и максимум. Холодный запуск до первого проверенного чтения измерять отдельной серией. |

Для объяснения результата собирать число клиентских RPC по роли, долю правильных первых предметных вызовов и размер полного обмена при фиксированном токенизаторе. Для ограниченных выдач проверять восстановление запрошенных данных по ID и продолжениям. Для навыка считать его загрузку и последующие вызовы в обеих сравниваемых группах, когда они фактически происходят. Потеря данных или посторонняя запись проваливает сценарий.

Сравнивать парные прогоны базовой и новой версий на одном хосте, модели, транспорте и снимке данных. Публиковать результат по типу задачи и размеру каталога. Портфельный показатель требует явных весов сценариев. Middleware FastMCP измеряет RPC. Для usage нужен журнал хоста, для подтверждения результата — проверяющая фикстура. [Сбор RPC](../src/biome_mcp/mcp/metrics.py) · [Подсчёт расхода](../tests/model_task_scoring.py)

#### Замеры на эталонных адаптерах

Приёмка от 4 декабря измеряет целые JSON-RPC ответы на `tools/list` по stdio с токенизатором `o200k_base`. Допуск — **не более 5% токенов полного каталога** и четыре инструмента в компактном профиле. Деревья взяты из работающих Cocos Creator 3.8.8 и libGDX 1.14.2. Компактные текстовые строки включают стабильные ID.

| Адаптер | Полный → компактный каталог, токены | Экономия каталога | Полное JSON-дерево → компактное дерево, токены |
|---|---:|---:|---:|
| Cocos | 15 136 → 555 | 96,3% | 760 → 300 |
| libGDX | 17 465 → 556 | 96,8% | 434 → 121 |

После добавления `tool_help(full=true)` повторный stdio-аудит измерил 568 токенов компактного листинга Cocos и 569 у libGDX. Полная карточка дерева по отдельному запросу заняла 265 и 367 токенов соответственно, включая оболочку JSON-RPC. Для обоих адаптеров аудит сверяет карточку с дескриптором из полного листинга. [Стенд](../tests/live_engine_efficiency.py)

В компактном профиле и CLI обычный обзор ограничен 50 узлами. Для выбранной ветки доступны глубина и страницы прямых детей. В CLI это `tree --children --root ID --limit N --json`, затем тот же запрос с `--cursor`. В libGDX параметр `--world` выбирает 3D-мир. Текст сообщает причину неполноты, JSON сохраняет поля продолжения даже при выборе отдельных полей. Результат с `stale_cursor` требует начать ветку заново. Полный профиль сохраняет типизированный API движка. [Команды для повторения](../tests/README.live-engine-efficiency.md)

Для процессных метрик адаптер FastMCP подключает middleware при создании сервера.

```python
from biome_mcp.mcp.compose import CompactMCP
from biome_mcp.mcp.metrics import ToolMetrics
from biome_mcp.metrics import MetricsCollector

metrics = MetricsCollector()
server = CompactMCP(
    "engine",
    middleware=[ToolMetrics(metrics)],
    cache_ttl=1,
    cache_scope="private",
)
```

- `metrics.snapshot()` содержит число входящих `tools/call` и `tools/list`, ошибок и отмен по методу. Для доли ошибок разделите `.errors` на `.requests` за один интервал. Отмена учитывается отдельно. При отсутствии запросов доля не определена.
- `.duration_ms` даёт p50 и p95 времени обработки по последним 256 запросам метода. `mcp.tools/list.count` показывает число инструментов в ответе. Аргументы и имена инструментов в метки не попадают. Внутренний вызов движка из `read_game_tool` не удваивает счётчик.
- Для статического каталога на примере задана секунда свежести. Адаптер выбирает TTL по частоте смены доступных инструментов. FastMCP принимает `cache_ttl` в секундах и публикует его в миллисекундах. Прежний словарь `biome_mcp.mcp.cache.CacheHint` относится к данным приложения.
- `BatchMetrics.round_trips_saved` оценивает сэкономленные клиентские вызовы по числу реально выполненных шагов. Тест с ранней остановкой требует нулевую экономию, если выполнен один шаг.

Из корня репозитория запустите модульные и клиентские тесты. Тесты клиента проверяют согласование версий, progress, ошибки, метаданные и ресурсные ссылки.

```sh
uv run --extra dev pytest -q
```

Установленные адаптеры Cocos и libGDX проверяются через stdio. Для сравнения стоимости всей задачи `model_task_efficiency.py` запускает один хост и модель в обоих профилях. Каждая попытка получает отдельную копию мира. Чтение сверяется с прямым запросом к мосту, запись — с состоянием мира после выполнения. В отчёт идут все входные и выходные токены хоста, включая попытки с ошибкой. При неполном usage или нуле успехов показатель на успех не определён. [Плейтесты](../tests/README.live-engine-efficiency.md)

В полностью измеренном парном плейтесте Codex CLI 0.173.0 arm64 и `gpt-6.2-sol` обе задачи — найти детей узла и проверить переименование — завершились в обоих профилях. Средний расход составил **130 278,5 токена на успех в полном и 96 964 в компактном**. В каждой из двух предшествующих серий одна попытка завершилась до получения usage. Общая стоимость по всем трём сериям неизвестна.

### План следующих интеграций

| Когда и где | Работа | Как принять |
|---|---|---|
| Ближайший релиз адаптеров Cocos и libGDX | Запускать `--catalog-only` при изменении каталога. Собрать p50/p95 и долю ошибок по одинаковым операциям и нагрузке. | Оба каталога проходят порог 95%. Сравнение задержек указывает адаптер, транспорт, число запросов и размер сцены. SLO задержки установить после базового замера. |
| Первый адаптер с длительной отменяемой операцией | Подключить штатный TasksExtension и хранилище заданий. Для событий выбрать поддерживаемый режим доставки по возможностям клиента. | Клиент получает результат, может отменить задание и после переподключения прочитать его конечное состояние. Повторный запрос результата выполняет ноль дополнительных записей в движок. |
| Первый многопользовательский HTTP-адаптер | Настроить проверку аудитории и области действия токена, ограничить discovery и прямой вызов одной политикой. | Два пользователя с разными правами видят только разрешённые объекты. Чужой результат и запрещённая прямая запись недоступны. |
| Следующий релиз спецификации и SDK | Сверить принятые SEP по HTTP/stdio, ETag, выдаче результатов и discovery. Для реализованных возможностей запустить официальные сценарии conformance и клиентские тесты Biome. | Публиковать поддержку по прошедшим сценариям и согласованной версии протокола. |

## Token Efficiency

Strategies for minimising LLM token consumption across MCP tool calls.

### Batch commands with result references

The Batch DSL (`batch/`) lets agents pack multiple tool calls in a single text block:
```
info: get_info
use_info target=$info.name count=$info.id
```
Variable refs (`$step_id.field`) chain results without LLM round-trips.

### Compact catalog in system prompt (progressive discovery)

`await generate_system_prompt(mcp)` (`mcp/catalog.py`) returns `# Tools` (grouped catalog
`ns: tool(p1,p2) | ...`, capped at `max_catalog_chars=800`) with optional batch and
`# Namespaces` hints. Tool schemas stay on the server side.
In the compact engine profile, `discover_tools` searches names, categories and summaries,
`tool_help` describes one signature. Pass `{"tool":"get_scene_tree","full":true}` to read
the selected MCP descriptor, including its input schema and any declared output schema.
`read_game_tool` and `edit_game_tool` dispatch to the typed handler.

For programmatic composition, start the adapter with `serve --profile full`. Install
`fastmcp[code-mode]==4.2.6` in the client environment and wrap the configured
FastMCP `Client` in `fastmcp.experimental.client.code_mode.CodeModeClient`. In its
`execute` script, `await call_tool(...)` returns the unwrapped structured value.
For example, the following script consumes the typed records fixture and returns one value
to the host. [Executable integration test](../tests/mcp/test_code_mode.py)

```python
rows = (await call_tool("records", {"collection": "scores"}))["rows"]
best = rows[0]
for row in rows:
    if row["score"] > best["score"]:
        best = row
return (await call_tool("details", {"key": best["key"]}))["value"]
```

The ordinary Biome server installation serves both clients.
The stdio catalog measurements apply to the compact four-tool profile.

### Cursor pagination (PageSpec / PageResult)

`models/pagination.py`: `PageSpec(limit=50, cursor=None)` decodes an opaque base64 offset cursor.
`PageResult.from_slice(items, offset, limit, total)` returns `items`, `total`, `next_cursor`, `has_more`.
Adapters can use this model when the underlying collection supports offset-based paging.

### SchemaGuard (fail fast on bad args)

`guards.py`: `SchemaGuard` checks args against `descriptor.params` (missing required, primitive type).
On violation it returns `DENY` with `INVALID_ARGUMENTS: ...` and an `elicit_prompt` showing the required signature.
An adapter can install this guard before a call reaches the application.

### CompactMCP schema hooks (truncate_descriptions)

`CompactMCP` applies `SchemaHook` callables to every registered tool schema:
- `strip_titles` — removes redundant `title` keys from JSON Schema properties
- `forbid_extra_properties` — tightens schema, reduces LLM hallucinated args
- `inject_descriptions` / `inject_extras` — adds only needed metadata
Adapters can stack a `truncate_descriptions` hook to cap description length.

### Conditional tool reads

`read_game_tool(etag=True)` returns a validator for the selected representation.
Send it back as `if_none_match`. The server reads current engine state before comparing.
An ordinary read returns the full representation even after another client reads the same data.

For direct `CompactMCP(etag_cache=True)` calls, the project-specific `_meta["dev.biome/etag"]`
identifies a successful single-text result of an explicitly read-only tool without an output
schema. Clients can echo the value in request `_meta["dev.biome/ifNoneMatch"]`.
A match returns `not_modified etag=<tag>`. Writes always execute, and errors, media and
structured results retain their original contract. This changes the earlier opt-in behavior,
which suppressed repeated calls across clients before the handler ran.

### gen_batch_examples() for LLM context injection

`dsl/codegen.py`: `gen_batch_examples(tools)` generates compact batch DSL examples
grouped by namespace with `$step_id.field` variable binding. A host can include examples when it explicitly selects the DSL guide.

### BatchMetrics for KPI tracking

`batch/executor.py`: `BatchMetrics` dataclass tracks per-batch execution KPIs:
`total_steps`, `ok_steps`, `failed_steps`, `skipped_steps`, `retried_steps`.
`round_trips_saved` property returns `max(0, ok_steps + failed_steps - 1)`.
Access via `executor.last_metrics` after `run()`.

### Skills and progress

Cocos and libGDX package their own batch instructions with their Python wheel. The default CLI invocation starts the compact server; `serve --profile full` exposes the typed catalog. `skills` lists installed guides offline and `skills NAME` prints one. Clients with the Skills extension can discover and read the guide through FastMCP. Other clients can read `biome://skills/NAME` or request the `batch_guide` prompt. All three entry points use the same adapter instructions. `generate_system_prompt` includes a guide only when the caller passes `batch=`.

`RequestProgressReporter(ctx.report_progress)` forwards inline batch step counts and status to the active FastMCP request. Durable jobs have a separate lifecycle in FastMCP's optional Tasks extension.

### CommandResult.hint for error recovery

`CommandResult.error("code", "msg", hint="try foo=bar")` — recovery instruction
for the LLM. `SchemaGuard` fills `hint` with the corrected call template on arg errors.
`GuardResult.elicit_prompt` pipes through to `hint` at the adapter level.

### ResourceRef for engine-agnostic resource links

`models/resource_ref.py`: `ResourceRef(uri, name, mime_type)` — engine-agnostic.
Converted to `mcp_types.ResourceLink` at the MCP boundary in adapters.
`CommandResult.resource_links` carries zero or more refs per result.

## Best Practices for Consumers

### Tool Design (for adapter developers)

- **Naming:** `namespace.verb_noun`, ≤20 chars. Noun-first groups in listings.
- **Params:** ≤4 per tool. Mark only truly required as `required=True`. Use enums in description.
- **Results:** Plain text by default. Measure savings on the adapter fixture. Actionable error messages.
- **Split read/write:** Separate tools compose in batch via `$ref`. Combined tools don't.
- **blast_radius:** 0=single-object, 1=scope, 2+=project. Maps to ToolAnnotations.

### Token Efficiency (for LLM agents)

1. **Use batch DSL** for >1 related command — saves N-1 round-trips
2. **Use conditional reads** when the caller already holds a previous representation
3. **Load the installed skill on demand** for adapter-specific examples
4. **Stack schema hooks:** `strip_titles` + `forbid_extra_properties` + `truncate_descriptions(80)`
5. **Use `on_error=skip`** in batch for optional steps — avoids LLM retry loops
6. **Use `PageSpec`** for large results — `limit=50` by default

### Guard Chain Setup (recommended order)

```python
guards = [
    SchemaGuard(),         # pre-validate args (fastest, catches most errors)
    RequiresGuard(caps),   # check capabilities
    ScopeGuard(namespaces),# restrict namespaces
    # adapter-specific guards (play_mode, compile_errors, etc.)
]
result = await run_guards(guards, descriptor, args)
```

### Error Recovery Pattern

```
LLM calls tool → SchemaGuard DENY with hint → LLM reads hint → corrected call
```
`hint` contains the corrected call template: `"scene.create name=<str> parent=<str>"`.
Measure recovery with invalid-call rate and requests needed to complete the operation.
