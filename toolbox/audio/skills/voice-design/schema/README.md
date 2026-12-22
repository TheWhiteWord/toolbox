# Voice-design schemas

JSON Schema (draft 2020-12) contracts for the artifacts in the
`voice-design` skill. Each file is standalone and complete; `$defs` are
included where the file needs them. Use the description schema that
matches the locked `request.type`; the workflow schema combines them.

The identity schema's option lists are examples, not an exhaustive set:
blends and mixes are allowed when coherent.

| File | Artifact |
|---|---|
| `description.quality.schema.json` | Description fragment, `quality` (voice + text only) |
| `description.with_context.schema.json` | Description fragment, `with_context` (+ context, no emotion) |
| `description.with_emotion.schema.json` | Description fragment, `with_emotion` (+ emotion, no context) |
| `description.both.schema.json` | Description fragment, `both` (+ context + emotion) |
| `identity.schema.json` | Ten-trait linguistic identity (+ optional summary) |
| `script.schema.json` | Script envelope (`{"script": "..."}`) |
| `verification.schema.json` | Verification report |
| `character-card.schema.json` | Delivered `<name>.json` character card |
| `workflow.schema.json` | Full workflow object (request + description + identity + script + prompt/meta) |