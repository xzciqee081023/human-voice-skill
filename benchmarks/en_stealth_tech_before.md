# Shipping an MCP Server in Production: Lessons Beyond the Hype

When teams first deploy an MCP server (`v1.4.2`) over `stdio`, the initial setup feels effortless — you wire up a few JSON-RPC handlers, test three prompts locally, and assume the transport layer is solved.

Here's the catch: production workloads are quietly reshaping how we think about local process IPC. After rolling out to 312 developer workstations, our `p99` tool latency spiked to `420 ms` — far above our `18 ms` local budget — and random requests began hanging silently.

Let's unpack what actually broke. This isn't just about buffer sizes — it's about newline translation and stream flushing under Windows. The real kicker was that Python's text-mode wrapper silently mangled framing headers inside `sys.stdout.buffer` whenever `readline()` encountered mixed line endings, thereby underscoring the broader implications of cross-platform stdio contracts.

Ultimately, debugging this served as a stark reminder: building reliable agent tooling isn't just about prompt design — it's about respecting protocol bytes, thereby highlighting the continued importance of disciplined systems engineering.
