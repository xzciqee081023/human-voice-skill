# Why Our MCP Server Hung on Windows (`v1.4.2` Postmortem)

Our `v1.4.2` MCP server passed every check on macOS and Linux, then stalled once we rolled it out to 312 Windows workstations. Local `p99` tool latency jumped from `18 ms` to `420 ms` before clients timed out.

The bug came down to `stdio` line endings. Our client sent `Content-Length` framed JSON-RPC messages, while the server read through Python's default text wrapper instead of raw binary `sys.stdout.buffer` and `readline()` on binary stdin. On Windows, `\n` got translated to `\r\n`, shifting the byte count by one byte per newline and leaving the parser blocked forever.

Switching stdin and stdout to unbuffered binary streams solved it. The fix took two lines, and `p99` dropped straight back to `18 ms`. Always test binary framing on Windows before shipping a `stdio` daemon.
