# R04. Ручной выбор навыка через CLI

FastMCP 4.2.6 проверен на локальном stdio-сервере с Biome `register_skills`. Исполняемый `fastmcp` должен быть доступен в `PATH`, чтобы клиент запустил дочерний сервер.

```sh
fastmcp list server.py --skills
fastmcp call server.py 'skill://biome-batch/SKILL.md'
```

Первая команда показала URI, описание и манифест, вторая вывела 542-байтный `SKILL.md`. В библиотеке FastMCP Client `get_skill(uri)` возвращает метаданные расширения, а `read_skill(uri)` собирает файлы с проверкой по манифесту. Возвращённый объект поддерживает выгрузку через `to_directory(path)`. [CLI](https://gofastmcp.com/docs/cli/client) · [FastMCP 4.2.6](https://github.com/PrefectHQ/fastmcp/blob/v4.2.6/docs/servers/skills.mdx)

**Отложить отдельную команду.** Для первого выпуска достаточно открыть справку из установленного адаптера стандартным запросом prompt/resource. Если нужен выбор полностью офлайн, общий `engine_cli` может читать тот же упакованный текст по имени. `SkillsDirectoryProvider` имеет смысл, когда сервер и CLI должны читать один каталог из нескольких файлов навыка. Проверка для такого выпуска — список и чтение из установленного пакета без движка и сети, соответствие текста опубликованному файлу. [Biome engine_cli](../../../src/biome_mcp/cli/engine.py) · [Agent Skills](https://agentskills.io/specification)
