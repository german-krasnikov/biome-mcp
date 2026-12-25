# biome-mcp

**Give your Python MCP server its own CLI. Test its tools without an AI.**

Library for FastMCP servers, not a ready-made server · Python 3.11+ · needs exactly FastMCP 4.2.6 · runs on your machine · MIT

[![An AI app calls frame_count with "twelve" and gets an error. The same call in a terminal gives the same error. With 12, both get 288 and a board of 288 squares lights up.](docs/assets/film.svg)](docs/cli-gallery.md#same-call-from-an-mcp-client-and-a-terminal)

Illustration of two tested calls. A script played the AI app. [See the commands and replies](docs/cli-gallery.md#same-call-from-an-mcp-client-and-a-terminal).

biome-mcp adds a command line to an MCP (Model Context Protocol) server built with FastMCP. The command ships inside your program, under your program's name. To try a tool now and then, [plain FastMCP is enough](#when-plain-fastmcp-is-enough).

[Quick start](#quick-start) · [Add it to your server](#add-it-to-your-fastmcp-server) · [Docs](https://german-krasnikov.github.io/biome-mcp/) · [Engine projects](#more-from-biome)

## Quick start

Build a small server with its own command, starting from an empty folder. You need Git and [uv](https://docs.astral.sh/uv/). `--python 3.11` makes uv download Python 3.11 if you do not have it.

**1. Create a project and add the library.** It is not on PyPI, so keep the Git address.

```sh
uv init --package --python 3.11 capture
cd capture
uv add "biome-mcp @ git+https://github.com/german-krasnikov/biome-mcp.git@bbedd5c6864a9c8bbe8bfdaec0b93997c7b86b97"
```

**2. Replace `src/capture/__init__.py` with this.** The function and the server are ordinary FastMCP. `main` adds the command, and `serve` starts the server for an AI client.

```python
from fastmcp import FastMCP
from biome_mcp.cli.app import BiomeCLI
from biome_mcp.cli.provider import MCPToolProvider

mcp = FastMCP("capture")


@mcp.tool
def frame_count(seconds: int, fps: int) -> int:
    """Calculate how many frames a capture will contain."""
    return seconds * fps


def serve():
    mcp.run(show_banner=False)


def main():
    BiomeCLI(MCPToolProvider(mcp), name="capture", serve=serve).dispatch()
```

**3. Call your function.** Write each argument as `name=value`.

```sh
uv run capture frame_count seconds=12 fps=24
```

```text
288
```

**If it fails:** `Failed to spawn` means you are outside the `capture` folder. `No module named 'fastmcp'` means the code ran without `uv run`.

**4. Install the command, then make it fail.**

```sh
uv tool install -e .
capture frame_count seconds=twelve fps=24
```

```text
1 validation error for call[frame_count]
seconds
  Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='twelve', input_type=str]
```

This is the text an MCP client receives for the same call. Your function did not run, and the exit code is 3. A help link and a FastMCP warning are left out here.

If the terminal cannot find `capture`, run `uv tool update-shell` and open a new one.

**5. Connect an AI client.** The command is `capture` and its argument is `serve`. For Claude Code, run this in the folder where you use it:

```sh
claude mcp add capture -- capture serve
claude mcp list
```

```text
capture: capture serve - ✔ Connected
```

If it says `Failed to connect`, check that `capture` runs in a new terminal. The connection is tested with Claude Code 2.1.358.

Now ask Claude Code: "Use the capture tool. How many frames are in 12 seconds at 24 fps?" We have not tested a chat in which a model calls the tool.

## What your command can do

- **Look around.** `capture help` lists the commands and `capture list` shows every tool. `capture describe frame_count` prints its arguments. `capture shell` keeps a prompt open. [See a session](docs/cli-gallery.md#4-run-a-tool-in-the-example-shell)
- **Work in scripts.** `frames=$(capture frame_count seconds=12 fps=24)` stores `288`. The exit code is 0 on success, 1 if your function fails, 2 for an unknown tool and 3 for invalid arguments.
- **Catch a typo.** `capture frame_cout` answers `error: tool 'frame_cout' not found. Did you mean: frame_count`.

For larger servers, the library has two more parts:

- **Pass results between steps.** In Python, `BatchExecutor` hands one step's result to the next through a handler you write. The terminal's `capture batch` only runs separate calls, and it continues after a failure. [See an example](docs/cli-gallery.md#5-execute-a-dependent-batch)
- **Show the AI fewer tools.** `AgentMCP` lists 4 tools in place of a long catalog that you supply. The [Cocos server](https://github.com/german-krasnikov/biome-cocos-mcp) does this for 137 tools. [Tool surfaces](docs/tool-surfaces.md)

## Add it to your FastMCP server

Check two things first:

- **FastMCP version.** Your server must use `from fastmcp import FastMCP`. Your project moves to FastMCP 4.2.6. If it pins another version, `uv add` fails.
- **Tools that need an MCP session.** A terminal call has no session and does not run your server's `lifespan`. Tools that use lifespan data, `ctx.info()`, session state or `ctx.elicit()` keep working over MCP, but fail in the terminal with exit code 1.

Your functions stay as they are. Run the `uv add` line from [step 1](#quick-start) in your project, add two imports and change the last line:

```diff
+from biome_mcp.cli.app import BiomeCLI
+from biome_mcp.cli.provider import MCPToolProvider
 ...
-    mcp.run()
+    BiomeCLI(MCPToolProvider(mcp), name="myserver", serve=mcp.run).dispatch()
```

Now `uv run python server.py list` shows your tools. Without arguments the program still starts the MCP server, so your existing client configuration keeps working. If your `mcp.run()` has arguments, write `serve=lambda: mcp.run(...)`.

To run it as `myserver`, make your project a package with a `[project.scripts]` entry, like the one `uv init --package` writes in the quick start.

## When plain FastMCP is enough

FastMCP has its own [command line](https://gofastmcp.com/cli/client). To try a tool now and then, use `fastmcp call`. It also runs tools that log, keep session state or use a `lifespan`. `fastmcp generate-cli` writes a separate client script for your server. For auth, HTTP deployment or tool search, use FastMCP directly.

Add biome-mcp when the command should ship inside your program, with a shell and separate exit codes for an unknown tool and a bad argument.

The two also check a wrong type in different places. This is `frame_count seconds=twelve fps=24` with FastMCP 4.2.6:

| Command | Reply | Exit |
|---|---|---:|
| `fastmcp call` | `Error: Argument seconds: Expected integer, got 'twelve'` | 1 |
| `capture` | `… Input should be a valid integer, …` | 3 |

`fastmcp call` checks the type in its own client, before it sends the call. `capture` hands the value to your server, so you read the error an MCP client receives. For a missing argument or a misspelled tool name, `capture` prints its own shorter message instead.

## How it works: one function, two ways in

[![Your AI app calls your program over MCP, and your terminal calls it through a Biome command. Both reach the same function and both get 288 back.](docs/assets/how-it-works.svg)](docs/tool-surfaces.md)

1. You register a function once. Here it is `frame_count`, and each lit square stands for one frame.
2. An AI app starts `capture serve` and calls the function over MCP.
3. In a terminal, Biome calls the same server code directly. No server has to be running.
4. FastMCP checks the argument types before your function runs, so `seconds=twelve` gives both sides the same error.

The terminal runs its own copy of your program. It does not see data that the AI app's copy keeps in memory.

## Limits and safety

- **Access.** Your tools run with your permissions. The library adds no sandbox and no undo.
- **No session in the terminal.** Tools that depend on an MCP session or a `lifespan` [fail there](#add-it-to-your-fastmcp-server).
- **Text that looks like a number.** The terminal turns `123` into a number and `yes` into true. A text parameter then rejects the value.
- **Versions.** The library needs exactly FastMCP 4.2.6. On December 25, 2026 the latest was [4.2.11](https://github.com/PrefectHQ/fastmcp/releases/tag/v4.2.11), which contains security fixes. biome-mcp 0.2.0 has no tagged release yet, so the quick start pins a commit.
- **Platforms.** Tested on macOS, and CI runs on Linux. Windows is untested, and `shell` needs Python's `readline` module.

## Documentation and contributing

| Goal | Page |
|---|---|
| See real commands and their output | [Terminal examples](docs/cli-gallery.md) |
| Choose between `BiomeCLI`, `CompactMCP`, `AgentMCP` and `BatchExecutor` | [Tool surfaces](docs/tool-surfaces.md) |
| Contribute: setup, tests and where a change belongs | [Development](docs/development.md) |
| Find your way in the source, as a maintainer or coding agent | [Source map](AI/README.md) · [Architecture](AI/architecture.md) |

## More from Biome

The first four each work with one engine. In the Godot project only the terminal command works today. Its MCP server does not start yet.

| Repository | What it does |
|---|---|
| [unity-biome-mcp](https://github.com/german-krasnikov/unity-biome-mcp) | Edit and playtest an open Unity project from an AI client, a terminal or a chat in the editor |
| [biome-cocos-mcp](https://github.com/german-krasnikov/biome-cocos-mcp) | Edit Cocos Creator scenes and assets from an MCP client or a terminal |
| [biome-libgdx-mcp](https://github.com/german-krasnikov/biome-libgdx-mcp) | Inspect and edit a running libGDX desktop game |
| [biome-godot-mcp](https://github.com/german-krasnikov/biome-godot-mcp) | Inspect and edit an open Godot .NET scene from a terminal |
| [biome-game-engine-core-mcp](https://github.com/german-krasnikov/biome-game-engine-core-mcp) | Shared editor contracts for adapter authors |

## License

[MIT](LICENSE)
