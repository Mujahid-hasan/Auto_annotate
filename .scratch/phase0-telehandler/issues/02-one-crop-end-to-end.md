# 02 — One crop, end to end

**What to build:** Send a single telehandler crop to the running model with the drafted class
definition, parse the JSON reply, and print the verdict, confidence and checklist. Proves the
server, the prompt rendering and the response parsing work together on real data before anything
runs at scale.

**Blocked by:** None — can start immediately.

**Status:** ready-for-agent

- [ ] A real crop returns a parsed verdict of `good`, `bad` or `uncertain`
- [ ] The rendered prompt is printed and its hash recorded with the reply
- [ ] A non-JSON or malformed reply is reported as an error and not silently coerced
- [ ] The server is confirmed healthy on the intended GPUs before the request is sent
- [ ] One request produces one line of output, the same shape the full run will produce
