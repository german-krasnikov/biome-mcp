# R05. Полнота дерева сцены

| Адаптер | Корень и ограничения | Семантика отсечения |
|---|---|---|
| Cocos | UUID, глубина 3 по умолчанию (0–64), лимит 1000 (1–1000) | Summary считает посещённые видимые узлы. В text/summary отражаются ограничения глубины и числа узлов, в JSON `truncated` учитывает только число узлов. |
| libGDX Stage | ID либо адрес Stage, глубина и лимит по умолчанию −1. Явные диапазоны 0–64 и 1–1000 | В JSON −1 снимает ограничение, в text/summary применяются 64/1000. Summary считает посещённые узлы. При явной глубине JSON может опустить потомков без `truncated`. |
| libGDX world | ID, глубина −1 (или 0–64), лимит 250 (1–4096) | Движок строит строки всего поддерева перед фильтрацией и лимитом. JSON/summary дают общий `count`, `eligible_count` до лимита и общий `truncated`. Text сообщает число пропущенных объектов. |

[Каталог Cocos](../../../../biome-cocos-mcp/server/src/cocos_mcp/tools/_generated_server.py#L32) · [Cocos tree](../../../../biome-cocos-mcp/cocos-extension/src/scene.ts#L25) · [Stage](../../../../biome-libgdx-mcp/runtime/src/main/java/dev/biome/gdx/SceneInspection.java#L142) · [World](../../../../biome-libgdx-mcp/runtime/src/main/java/dev/biome/gdx/WorldDomain.java#L223)

Cocos строит диагностический путь из имён через `/`. Тёзки и имя с разделителем могут дать одинаковую строку. Для дочитывания и изменения нужен UUID. Stage кодирует разделители имени и добавляет порядковый `#n` одноимённым соседям. Путь адресуем в текущем дереве, при перестановке может указывать на другого актёра. Для действия после чтения использовать живой `actor-…` ID. Для world использовать ID объекта. [Cocos walk](../../../../biome-cocos-mcp/cocos-extension/src/scene.ts#L102) · [Stage SceneTree](../../../../biome-libgdx-mcp/runtime/src/main/java/dev/biome/gdx/SceneTree.java) · [World](../../../../biome-libgdx-mcp/runtime/src/main/java/dev/biome/gdx/WorldDomain.java#L233)

AgentMCP при `output="text"` без проекции подставляет `format="text"` и `max_nodes=limit` (50 по умолчанию), если пользователь не задал их. Общий предел текста 16 000 символов. `output="json"` без явных аргументов использует штатные умолчания движка. Прямой вызов в полном профиле тоже подчиняется ограничениям движка. [AgentMCP](../../../src/biome_mcp/mcp/agent_surface.py#L118)

В живом аудите libGDX world полный ответ и компактный текст дали 431 и 96 токенов JSON-RPC. Проверены один подкорень, ID по запросу и равенство opt-in JSON штатному ответу. Для Cocos в контрольном прогоне измерен каталог. [Аудит](../../../tests/live_engine_efficiency.py#L208) · [Замеры](../measurements.md)

Сохранить компактный обзор. Возвращать причину неполноты и применимый способ продолжить. На глубоких и широких фикстурах сверять множество и порядок восстановленных ID с эталоном нужной ветви. Проверять дубли имён, разделители, перестановку соседей и действие ровно над выбранным ID. [Anthropic](https://www.anthropic.com/research/writing-tools-for-agents#optimizing-tool-responses-for-token-efficiency)
