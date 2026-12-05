# Five terminal tasks

See how a consumer uses the shared CLI for discovery, signatures, effect labels, and installed skills.

These examples use the **Cocos MCP CLI**, a consumer of the library, because this repository does not ship a standalone CLI. They were recorded on Cocos MCP revision `d8296de` with its locked dependencies. The commands read local discovery data and do not open Creator, query a scene, or execute a tool.

Use Git, Python 3.11 or later and [uv](https://docs.astral.sh/uv/). Run all the commands below from the adapter checkout.

```sh
git clone https://github.com/german-krasnikov/biome-cocos-mcp.git
cd biome-cocos-mcp
```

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


## 4. Check the batch signature

Confirm the batch argument and the possibility of writes before forwarding a command.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --project server --locked --no-dev cocos-mcp describe execute_batch</code></pre>
<pre><code>execute_batch(commands:list) [RW]
Run a validated batch of scene reads or atomic supported property edits.</code></pre>
</details>


## 5. Check the node property signature

Confirm that this read takes a node UUID, not a scene label.

<details>
<summary>Command and recorded output</summary>
<pre><code>uv run --project server --locked --no-dev cocos-mcp describe get_node_properties</code></pre>
<pre><code>get_node_properties(node_uuid:string) [RO]
Inspect local transforms and components of a node.</code></pre>
</details>
