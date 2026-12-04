# R12. Контракт пакетного вызова

Оба адаптера принимают `execute_batch(commands=[{"cmd":…,"args":{…}}])`, максимум 64 шага. Пропущенное `args` означает пустой объект. `$label.field` и `on_error=skip/retry` относятся к текстовому DSL общего CLI. Полный MCP-профиль публикует сигнатуру через `inputSchema`, но её список JSON-значений не описывает ограничения каждого шага. В компактном профиле использовать `tool_help` и вызывать `edit_game_tool(tool="execute_batch", args=…)` даже для пакета чтений, поскольку сам инструмент помечен как запись. Оба профиля доступны через `serve --profile compact|full`. [BATCH_GUIDE](../../../src/biome_mcp/mcp/skills.py#L12) · [Cocos inputSchema](../../../../biome-cocos-mcp/server/src/cocos_mcp/tools/_generated_server.py#L142) · [libGDX inputSchema](../../../../biome-libgdx-mcp/server/src/libgdx_mcp/tools/_generated_server.py#L1455) · [CLI](../../../src/biome_mcp/cli/engine.py#L20)

**Cocos.** От одного шага. Пакет разрешённых чтений возвращает `mode: read` и `results`. Транзакция из `rename_node` и `set_node_active` возвращает `mode: atomic`, `count` и `scene_uuid` и создаёт одну операцию undo. Смешанный пакет отклоняется. Неподтверждённый откат или завершение записи истории дают `unknown_outcome`. Сценарий live-теста проверяет чтение, отказ для удаления и undo. [Код](../../../../biome-cocos-mcp/cocos-extension/src/batch.ts#L20) · [Тест](../../../../biome-cocos-mcp/tests/live-batch.cjs#L11)

**libGDX Stage.** Разрешённые чтения смешиваются с переименованием, изменением свойств, трансформаций и порядка соседей. Успех возвращает `results` и `count`, записанные изменения группируются в один undo. Ошибка выполнения даёт `batch_failed` после отката, сбой отката — `batch_rollback_failed`. Пустой список проходит проверку размера и даёт ноль результатов. Сценарий live-теста сверяет fingerprint после отката и undo. [Чтения](../../../../biome-libgdx-mcp/runtime/src/main/java/dev/biome/gdx/SceneInspection.java#L29) · [Транзакция](../../../../biome-libgdx-mcp/runtime/src/main/java/dev/biome/gdx/SceneDomain.java#L393) · [Тест](../../../../biome-libgdx-mcp/tests/live_scene.py#L116)

Live-аудит libGDX подтвердил два элемента `results` для одного MCP-вызова и совпадение с CLI JSON. Для Cocos этот аудит проверял только каталог. [Аудит](../../../tests/live_engine_efficiency.py#L289) · [Замеры](../measurements.md)

```sh
libgdx-mcp call execute_batch '{"commands":[{"cmd":"get_scene_tree","args":{"depth":0}},{"cmd":"get_scene_tree","args":{"depth":1}}]}' --json
```

Приёмка справки — прогнать опубликованные примеры через установленный CLI и оба MCP-профиля каждого адаптера, включая допустимый пакет записи и проверку результата/undo. Для двух чтений сравнить один пакет с двумя прямыми клиентскими RPC. Считать токены на успех и p95 при сопоставимом результате.
