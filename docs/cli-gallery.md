# Five terminal tasks

## Watch the recorded tasks

![Animated terminal showing five commands and their recorded output.](assets/readme-cli.svg)

The copyable commands and output are listed under each task below.

![Illustrative Claude Desktop-style replay of the same five recorded terminal results.](assets/readme-mcp.svg)

The Claude Desktop-style reel replays recorded terminal results. It does not show a live Claude conversation or MCP session.

See how a consumer uses the shared CLI for discovery, signatures, effect labels, and installed skills.

The first three tasks use the **Cocos MCP CLI**, a consumer of the library, because this repository does not ship a standalone CLI. They were recorded on Cocos MCP revision `d8296de` with its locked dependencies. The commands read local discovery data and do not open Creator, query a scene, or execute a tool.

Use Git, Python 3.11 or later and [uv](https://docs.astral.sh/uv/). Run the first three commands from the adapter checkout.

<details>
<summary>Prepare the example environment</summary>
<pre><code>git clone https://github.com/german-krasnikov/biome-cocos-mcp.git
cd biome-cocos-mcp</code></pre>
</details>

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

## 4. Call a frame-count tool

From your Biome MCP checkout, use FastMCP to call the local example server. The registered tool computes the number of frames in a twelve-second capture at 24 frames per second.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --no-dev python docs/gallery-example.py tool --seconds 12 --fps 24</code></pre>
<pre><code>Capture length: 288 frames</code></pre>
</details>


## 5. Execute a dependent batch

From your Biome MCP checkout, estimate capture storage. The executor passes the first step’s frame count into the storage calculation as a named result reference.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --no-dev python docs/gallery-example.py batch --seconds 12 --fps 24 --kib-per-frame 128</code></pre>
<pre><code>Capture length: 288 frames
Estimated storage: 36,864 KiB</code></pre>
</details>
