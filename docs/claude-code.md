# Claude Code running the CLI

Tasks 1–3 inspect the Cocos adapter’s local catalog. Tasks 4–5 run this repository’s real FastMCP example and invoke its dependent batch. The Cocos adapter uses the shared Biome MCP library, but the library itself installs no CLI.

![Replay of five real Claude Code Bash calls and their recorded standard output.](assets/readme-claude-code.svg)

This replay comes from a Claude Code 2.1.337 `-p --output-format stream-json` session, not the illustrative Claude Desktop-style demo. Each Bash invocation and its standard output are reproduced below. Session identifiers, account information, and assistant narration are omitted. Replay timings are edited for readability.

<details>
<summary>Reproduce the session</summary>
<p>Use Git, Python 3.11 or later, and uv. In a temporary parent directory, put this checkout in biome-mcp/, check out Cocos MCP at 96474e0 in cocos-source/, and start Claude Code from a third, empty sibling directory. The captures use the relative paths shown below.</p>
<p>Sign in to Claude Code. Use print mode with <code>--verbose --output-format stream-json --tools Bash --strict-mcp-config --no-session-persistence</code>. Allow only the five exact commands in the temporary fixture. Ask Claude to issue each command once, as a separate Bash call, then inspect the resulting tool output. The same commands also run directly in a terminal.</p>
</details>

[Download the sanitized Bash and stdout events](assets/claude-code-capture.json).

## 1. Find the asset lookup tool

<details>
<summary>Recorded Bash command and stdout</summary>
<pre><code>uv run --project ../cocos-source/server --locked --no-dev cocos-mcp list get_asset_info</code></pre>
<pre><code>get_asset_info</code></pre>
</details>

## 2. Read the scene tool schema

<details>
<summary>Recorded Bash command and stdout</summary>
<pre><code>uv run --project ../cocos-source/server --locked --no-dev cocos-mcp describe get_scene_tree</code></pre>
<pre><code>get_scene_tree(depth:int=3, format:string=&quot;json&quot;, root_id:string=&quot;&quot;, max_nodes:int=1000, include_ids:bool=false) [RO]
Inspect the active scene hierarchy.</code></pre>
</details>

## 3. Find the installed batch skill

<details>
<summary>Recorded Bash command and stdout</summary>
<pre><code>uv run --project ../cocos-source/server --locked --no-dev cocos-mcp skills</code></pre>
<pre><code>cocos-batch	Inspect and edit a Cocos Creator scene using execute_batch.</code></pre>
</details>

## 4. Call the frame-count tool

<details>
<summary>Recorded Bash command and stdout</summary>
<pre><code>uv run --project ../biome-mcp --no-dev python ../biome-mcp/docs/gallery-example.py tool --seconds 12 --fps 24</code></pre>
<pre><code>Capture length: 288 frames</code></pre>
</details>

## 5. Execute a dependent batch

<details>
<summary>Recorded Bash command and stdout</summary>
<pre><code>uv run --project ../biome-mcp --no-dev python ../biome-mcp/docs/gallery-example.py batch --seconds 12 --fps 24 --kib-per-frame 128</code></pre>
<pre><code>Capture length: 288 frames
Estimated storage: 36,864 KiB</code></pre>
</details>
