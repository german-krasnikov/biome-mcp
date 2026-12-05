# Five terminal tasks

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
