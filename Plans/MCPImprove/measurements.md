# Контрольные замеры • 3 декабря 2026

Это базовая серия до миграции. Замеры сборки 0.2.0 и команды для их воспроизведения приведены в [приёмке FastMCP 4.2.6](acceptance-4.2.6.md).

Рабочая копия Biome на `d6c8112` включает изменения SDK и FastMCP из предыдущего этапа. Cocos — `1c4589e`, libGDX — `466e8b9`. Локально установлены `fastmcp 4.2.6` и `mcp 2.3.0`. Модель для выполнения задания в этих опытах не запускалась. Отдельно прошли все 106 тестов командой `uv run --extra dev --extra fastmcp pytest -q tests/mcp tests/batch`.

## Ответы адаптеров

Повторный запуск `tests.live_engine_efficiency cocos --catalog-only` и полного `tests.live_engine_efficiency libgdx` прошёл. Подставляли текущий `src` первым в `PYTHONPATH`, использовали CLI из виртуального окружения каждого соседнего адаптера. Единица для MCP — одна полная строка ответа JSON-RPC, для CLI — stdout. Токенизатор `o200k_base`, tiktoken 0.14.0. [Порядок запуска](../../tests/README.live-engine-efficiency.md) · [Что именно проверяется](../../tests/live_engine_efficiency.py)

| Операция | Исходный ответ → компактный | Токены |
|---|---:|---:|
| Cocos, список инструментов | 63 929 → 2 291 байт | 13 905 → 547 |
| libGDX, список инструментов | 72 582 → 2 292 байта | 16 109 → 548 |
| libGDX, чтение дерева мира | 1 663 → 297 байт | 431 → 96 |
| libGDX CLI, JSON → текст дерева | 667 → 77 байт | 181 → 27 |
| libGDX, отдельные ответы поиска / справки | 225 / 375 байт | 66 / 107 |
| libGDX, совпавший ETag дерева | 237 байт | 75 |

Дерево libGDX прочитано в одноразовой живой 3D-сцене. После изменения сцены старый ETag вернул новое дерево. Дерево Cocos в этом прогоне не измерялось. Доля экономии только для каталога — 96,1% у Cocos и 96,6% у libGDX. Эти цифры не учитывают повторные поиски, историю клиента и ответы модели.

Независимый повтор на живом libGDX с выборкой `fields=["objects"]` сравнил одинаковые строки в двух представлениях. В том прогоне тело TSV заняло **70** токенов, тело JSON — **167**. Полные ответы заняли соответственно 164 и 233 токена. Идентификаторы объектов и их токенизация могут различаться между запусками. [Проверка форматов](research/06-formats.md)

## Цена условного чтения вместе с запросом

На отдельной одноразовой 3D-сцене libGDX вызвали `read_game_tool(tool="get_world_tree")` трижды без изменений сцены. Записали строку stdio, которую посылает `Stdio.send` из аудита, и соответствующий `last_response`. Обе строки посчитаны тем же токенизатором по отдельности. В запросе присутствуют обычные метаданные современной версии протокола. Второй вызов добавил `etag=True`, третий передал выданный тег через `if_none_match`.

| Вариант | Запрос | Ответ | Весь обмен, токены сериализации |
|---|---:|---:|---:|
| Обычное чтение | 99 | 96 | 195 |
| Чтение с выдачей тега | 104 | 109 | 213 |
| Подтверждённое совпадение | 116 | 75 | 191 |

В этом примере выдача тега стоила дополнительно 18 токенов, каждое совпадение сэкономило 4. При тех же длинах сообщений пять последующих совпадений окупают первоначальную выдачу. Это расчёт из трёх измеренных обменов. Другой размер дерева, содержимое тега, частота изменений и представление запросов в хосте меняют результат. Для разового короткого чтения оставить обычный вызов.

## Контрольный опыт с готовым поиском FastMCP

Cocos, живой stdio-каталог без открытого редактора. Первый вариант — штатный `discover_tools(query, limit=3)` компактного профиля. Второй — полный каталог через штатный FastMCP proxy с `BM25SearchTransform(max_results=3)` с сериализатором по умолчанию и со штатным Markdown-сериализатором. Клиентом вызвали только поиск. Подсчитали токены текста выданных блоков, объединённых переводом строки, без конверта JSON-RPC. Проверка попадания — буквальное вхождение заранее выбранного имени в текст выдачи. Малый ручной набор иллюстрирует стоимость и ошибки поиска. [Нативная трансформация](https://gofastmcp.com/docs/servers/transforms/tool-search) · [Реализация Biome](../../src/biome_mcp/mcp/agent_surface.py)

| Запрос | Искомый инструмент | Biome, токены / найден | BM25 JSON, токены / найден | BM25 Markdown, токены / найден |
|---|---|---:|---:|---:|
| `scene tree` | `get_scene_tree` | 12 / да | 362 / да | 118 / да |
| `get_scene_tree` | `get_scene_tree` | 6 / да | 371 / да | 126 / да |
| `project path` | `get_editor_status` | 2 / нет | 314 / нет | 98 / нет |
| `дерево сцены` | `get_scene_tree` | 2 / нет | 0 / нет | 6 / нет |

Вручную выбрана одна целевая операция для каждого запроса. Для неоднозначного `project path` иной инструмент мог бы помочь в другом задании. Профили возвращают разный объём сведений. В результате BM25 уже есть сигнатуры, для Biome может понадобиться `tool_help`. Эксперимент не сравнивает точность моделей, полный расход до успешной операции или производительность proxy. Для следующего испытания фиксируем целевой объект и правильную операцию, учитываем справку, повторные запросы и ошибки.

Воспроизведение из корня Biome, с установленным соседним Cocos-адаптером:

```sh
uv run --extra fastmcp --with tiktoken python - <<'PY'
import asyncio
import os
from pathlib import Path
from fastmcp import Client
from fastmcp.server import create_proxy
from fastmcp.server.transforms.search import (
    BM25SearchTransform,
    serialize_tools_for_output_markdown,
)
from fastmcp.client.transports import StdioTransport
import tiktoken

enc = tiktoken.get_encoding("o200k_base")


def tokens(text):
    return len(enc.encode(text, disallowed_special=()))


async def main():
    root = Path.cwd()
    cmd = str((root.parent / "biome-cocos-mcp/server/.venv/bin/cocos-mcp").resolve())
    env = {**os.environ, "PYTHONPATH": str(root / "src")}

    def transport(compact):
        return StdioTransport(
            cmd, args=["serve", "--profile", ("compact" if compact else "full")], env=env
        )

    proxy = create_proxy(transport(False))
    proxy.add_transform(BM25SearchTransform(max_results=3))
    markdown = create_proxy(transport(False))
    markdown.add_transform(
        BM25SearchTransform(
            max_results=3, search_result_serializer=serialize_tools_for_output_markdown
        )
    )
    pairs = [
        ("scene tree", "get_scene_tree"),
        ("get_scene_tree", "get_scene_tree"),
        ("project path", "get_editor_status"),
        ("дерево сцены", "get_scene_tree"),
    ]
    for label, backend in [("agent", transport(True)), ("native", proxy), ("markdown", markdown)]:
        async with Client(backend, timeout=25) as client:
            tl = await client.list_tools()
            print(label, "list", len(tl), flush=True)
            for q, target in pairs:
                args = {"query": q}
                if label == "agent":
                    args["limit"] = 3
                r = await client.call_tool(
                    "discover_tools" if label == "agent" else "search_tools", args
                )
                visible = "\n".join(x.text for x in r.content if hasattr(x, "text"))
                print(
                    label,
                    q,
                    "text_tokens",
                    tokens(visible),
                    "contains target",
                    target in visible,
                    flush=True,
                )


asyncio.run(main())
PY
```

## Проверка публикации навыков через исполняемые адаптеры

В тех же копиях через FastMCP Client открыты четыре stdio-сервера. Для каждой пары «движок, профиль» вызваны `list_tools()`, `list_resources()` и `list_prompts()`; проверен `server_capabilities.extensions`. У Cocos в полном профиле 137 инструментов, у libGDX — 156, в компактных по четыре. Во всех четырёх случаях списки обычных ресурсов и подсказок пусты, расширения не объявлены. `register_skills` проверен отдельно на тестовом сервере. Его вызов и примеры для конкретного адаптера нужны в производственной фабрике. [Общая регистрация](../../src/biome_mcp/mcp/skills.py) · [Интеграционный тест](../../tests/mcp/test_fastmcp_integration.py)

Повторили этот контроль без `PYTHONPATH`, запуская установленные CLI из виртуальных окружений адаптеров с рабочим каталогом `/tmp`. Результаты всех четырёх запусков совпали: 137/156 инструментов в полном профиле, по четыре в компактном, ноль prompts и обычных resources, расширения отсутствуют.
