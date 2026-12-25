# Terminal examples

## Same call from an MCP client and a terminal

One function answers an MCP client and a terminal command. A script plays the AI side here: it is an MCP client, and no model takes part. The commands ran on December 25, 2026 on macOS with Python 3.11, FastMCP 4.2.6 and biome-mcp commit `bbedd5c`.

Create the project with step 1 of the [quick start](https://github.com/german-krasnikov/biome-mcp#quick-start). Then replace `src/capture/__init__.py` with this:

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

Install the command from the project folder:

```sh
uv tool install -e .
```

### The call that fails

```sh
capture frame_count seconds=twelve fps=24
```

```text
1 validation error for call[frame_count]
seconds
  Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='twelve', input_type=str]
    For further information visit https://errors.pydantic.dev/2.14/v/int_parsing
```

The exit code is 3. FastMCP also writes a warning to stderr:

```text
[12/25/26 05:49:08] WARNING  Invalid arguments for tool           server.py:1718
                             'frame_count': {'error_count': 1,
                             'error_types': ['int_parsing']}
```

### The call that works

```sh
capture frame_count seconds=12 fps=24
```

```text
288
```

The exit code is 0.

### Compare both sides

Save this as `compare.py` in the project folder. It starts `capture serve`, sends each call over MCP, runs the same call as a terminal command and compares the two texts.

```python
import asyncio
import subprocess

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


async def main():
    async with Client(StdioTransport("capture", ["serve"])) as client:
        for seconds in ("twelve", 12):
            call = {"seconds": seconds, "fps": 24}
            reply = await client.call_tool("frame_count", call, raise_on_error=False)
            shell = subprocess.run(
                ["capture", "frame_count", f"seconds={seconds}", "fps=24"],
                capture_output=True, text=True,
            )
            same = shell.stdout.rstrip("\n") == reply.content[0].text
            print(
                f"seconds={seconds}: MCP error={reply.is_error}, "
                f"exit={shell.returncode}, same text={same}"
            )


asyncio.run(main())
```

```sh
uv run python compare.py
```

```text
seconds=twelve: MCP error=True, exit=3, same text=True
seconds=12: MCP error=False, exit=0, same text=True
```

The server's log lines on stderr are left out. This covers these two calls. Other calls can differ:

- The command reports a missing argument itself, as `error: missing required: fps`. An MCP client gets FastMCP's longer text.
- The terminal guesses value types. For a text parameter, `name=123` arrives as a number and is rejected.
- A terminal call has no MCP session and does not run the server's `lifespan`. Tools that need either fail there.

## Watch the recorded tasks

**Claude Code** · Five short developer requests and the results observed in real tool runs.

![Replay of five developer requests and their observed results.](assets/claude-code-terminal.svg)

**Claude Desktop-style replay** · An illustrative conversation using the same observed results, not a recorded Desktop or native MCP session.

![Illustrative Claude Desktop conversations showing the same requests and outcomes.](assets/readme-mcp.svg)

**Interactive CLI** · The framework example opens its own shell. The Cocos adapter’s catalog commands run in the ordinary terminal.

![Animated terminal showing five commands and their recorded output.](assets/readme-cli.svg)

[Read the Claude Code commands and outputs](claude-code.md). Each terminal task also includes copyable commands and output below.

See how a consumer uses the shared CLI for discovery, signatures, effect labels, and installed skills.

The first three tasks use the **Cocos MCP CLI**, a consumer of the library, because this repository does not ship a standalone CLI. They were recorded on Cocos MCP revision `d8296de` with its locked dependencies. The commands read local discovery data and do not open Creator, query a scene, or execute a tool.

Use Git, Python 3.11 or later and [uv](https://docs.astral.sh/uv/). Run the first three commands from the adapter checkout.

<details>
<summary>Prepare the example environment</summary>
<pre><code>git clone https://github.com/german-krasnikov/biome-cocos-mcp.git
cd biome-cocos-mcp</code></pre>
</details>

The Cocos adapter’s CLI does not expose a `shell` subcommand. Task 4 demonstrates the framework’s REPL through a separate local Python example.

## 1. Find the asset lookup tool

Locate a command before supplying an asset selector.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --project server --locked --no-dev cocos-mcp list get_asset_info</code></pre>
<pre><code>get_asset_info</code></pre>
</details>


## 2. Read the scene tool schema

Check which arguments the scene read accepts and note its read-only effect.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --project server --locked --no-dev cocos-mcp describe get_scene_tree</code></pre>
<pre><code>get_scene_tree(depth:int=3, format:string=&quot;json&quot;, root_id:string=&quot;&quot;, max_nodes:int=1000, include_ids:bool=false) [RO]
Inspect the active scene hierarchy.</code></pre>
</details>


## 3. Find the installed batch skill

Discover the local operation instructions without starting an MCP server.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --project server --locked --no-dev cocos-mcp skills</code></pre>
<pre><code>cocos-batch	Inspect and edit a Cocos Creator scene using execute_batch.</code></pre>
</details>


The last two tasks use the project library directly. Run them from your checkout of this repository, using the checked-in [example script](gallery-example.py).

## 4. Run a tool in the example shell

Launch a small CLI built with the framework’s `BiomeCLI` and `MCPToolProvider`. It uses the library’s REPL and a local FastMCP tool. This is the checked-in Python example, not a command installed by the library or provided by `cocos-mcp`. Run it in an interactive terminal with Python’s `readline` module available.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --no-dev python docs/gallery-example.py shell</code></pre>
<pre><code>Interactive shell. Type &#x27;help&#x27; for commands, Ctrl-D to exit.
capture&gt; help
Usage: capture &lt;command|tool&gt; [args]

Commands:
  help       Show this help or help for a command
  list       List available tools
  describe   Show tool schema and parameters
  call       Call a tool (shortcut: &lt;tool&gt; [key=value ...])
  batch      Execute batch DSL
  shell      Interactive REPL with tab-completion
  serve      Start MCP stdio server
capture&gt; frame_count seconds=12 fps=24
288
capture&gt; exit</code></pre>
</details>

The example exits to your ordinary terminal when you type `exit` or press Ctrl+D. The terminal reel abbreviates the help menu and runs `clear` only after returning to the terminal.

## 5. Execute a dependent batch

From your Biome MCP checkout, estimate capture storage. The executor passes the first step’s frame count into the storage calculation as a named result reference.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --no-dev python docs/gallery-example.py batch --seconds 12 --fps 24 --kib-per-frame 128</code></pre>
<pre><code>Capture length: 288 frames
Estimated storage: 36,864 KiB</code></pre>
</details>
