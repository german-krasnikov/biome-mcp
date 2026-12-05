# Developer requests with Claude Code

These requests exercise a small FastMCP tool and the shared batch executor from a local Python example. This library does not install a standalone executable.

![Replay of natural-language requests and verification results from five Claude Code runs.](assets/claude-code-terminal.svg)

Each short English request was sent to Claude Code 2.1.337. The outcomes summarize actual tool output. The visual replay is edited for clarity and pacing. The separate Desktop-style reel illustrates the same tasks without claiming a recorded Desktop session or native Desktop integration.

<details>
<summary>Reproduce the fixture and inspect the capture</summary>
<p>From this repository’s checkout, use Python 3.11+ and uv. All commands below run against the local example tool, not a live engine.</p>
<p>The capture used print mode with a five-task command allowlist and no other tools exposed. The replay shows the requests and observed outcomes, not the underlying commands.</p>
</details>

[Download the sanitized records](assets/claude-code-capture.json) or [open the terminal gallery](cli-gallery.md).

## 1. What inputs should my frame-count tool expose?

The tool requires two integers: seconds and fps.

<details>
<summary>Recorded command and tool output</summary>
<pre><code>uv run --no-dev python docs/gallery-workflow.py schema</code></pre>
<pre><code>frame_count requires two integer inputs: seconds and fps.</code></pre>
</details>

## 2. Does the frame-count tool handle these three test cases?

All three checks passed. The tool returned 288, 120, and 0 frames for the three test cases.

<details>
<summary>Recorded command and tool output</summary>
<pre><code>uv run --no-dev python docs/gallery-workflow.py test</code></pre>
<pre><code>12 s at 24 fps → 288 frames
2 s at 60 fps → 120 frames
0 s at 24 fps → 0 frames
3/3 tool checks passed.</code></pre>
</details>

## 3. What happens if I pass “twelve” instead of a number?

The tool rejected “twelve” as an invalid integer and returned no frame count.

<details>
<summary>Recorded command and tool output</summary>
<pre><code>uv run --no-dev python docs/gallery-workflow.py invalid</code></pre>
<pre><code>[12/05/26 13:56:24] WARNING  Invalid arguments for tool           server.py:1718
                             &#x27;frame_count&#x27;: {&#x27;error_count&#x27;: 1,
                             &#x27;error_types&#x27;: [&#x27;int_parsing&#x27;]}
Input rejected: seconds must be an integer. No frame count was returned.</code></pre>
</details>

## 4. How many frames do I need for twelve seconds at 24 fps?

Twelve seconds at 24 fps needs 288 frames.

<details>
<summary>Recorded command and tool output</summary>
<pre><code>uv run --no-dev python docs/gallery-example.py tool --seconds 12 --fps 24</code></pre>
<pre><code>Capture length: 288 frames</code></pre>
</details>

## 5. Estimate storage for that capture at 128 KiB per frame.

The batch passed the 288-frame result to the storage estimate: 36,864 KiB.

<details>
<summary>Recorded command and tool output</summary>
<pre><code>uv run --no-dev python docs/gallery-example.py batch --seconds 12 --fps 24 --kib-per-frame 128</code></pre>
<pre><code>Capture length: 288 frames
Estimated storage: 36,864 KiB</code></pre>
</details>
