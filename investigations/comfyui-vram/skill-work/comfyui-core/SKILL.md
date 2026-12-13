---
name: comfyui-core
description: ComfyUI graph knowledge — workflow JSON format, data types, standard pipeline patterns, core node catalog, KSampler defaults, model sourcing. The executor's reference when building or reading graphs; running pipelines on this rig is the comfyui-image-generation skill.
version: 0.1.0
author: graphic
license: MIT
category: graphic
metadata:
  hermes:
    tags: [graph, workflow, data-types]
    related_skills: ["comfyui-image-generation", "comfyui-troubleshooting"]
---

# ComfyUI Core Knowledge (graph reference)

**What this skill holds:** model-agnostic ComfyUI *graph* knowledge — how a
workflow JSON is structured, what the data types are, how the standard
pipelines wire together, what each core node takes and returns, what KSampler
parameters mean, and how to source missing models.

**What it deliberately does NOT hold** (so it never drifts against the rig):
running pipelines, the operator loop, tool behavior, VRAM handling, topology —
all of that lives in the `comfyui-image-generation` skill. Their MCP-specific
execution patterns (async enqueue + background monitoring, workflow-library
tools, queue semantics) were removed in the port: on this rig renders run
synchronously and the toolbox-utils guard manages VRAM — follow the operator
skill's loop, never this file's history.

## Workflow JSON Format (API format)

ComfyUI workflows are JSON objects mapping string node IDs to node definitions:

```json
{
  "1": {
    "class_type": "CheckpointLoaderSimple",
    "inputs": { "ckpt_name": "sd_xl_base_1.0.safetensors" },
    "_meta": { "title": "Load Checkpoint" }
  },
  "2": {
    "class_type": "CLIPTextEncode",
    "inputs": { "text": "a cat", "clip": ["1", 1] },
    "_meta": { "title": "Positive Prompt" }
  }
}
```

### Key rules

- Node IDs are strings of integers (`"1"`, `"2"`, …)
- `class_type` is the exact Python class name of the node
- `inputs` contains both widget values (scalars) and connections (arrays)
- Connections are `["sourceNodeId", outputIndex]` — the first element is the
  string node ID, the second the 0-based index into the source node's outputs
- `_meta` is optional, display titles only

```json
"model": ["1", 0]       // node 1's first output (MODEL)
"clip": ["1", 1]        // node 1's second output (CLIP)
"vae": ["1", 2]         // node 1's third output (VAE)
"positive": ["2", 0]    // node 2's first output (CONDITIONING)
"samples": ["5", 0]     // node 5's first output (LATENT)
"images": ["6", 0]      // node 6's first output (IMAGE)
```

### API format vs frontend (Web UI) format

- **API format** `{ "1": { class_type, inputs }, … }` — the executable form:
  compact, no layout. What gets submitted.
- **Frontend format** `{ "nodes": [...], "links": [...] }` — carries layout
  positions, groups, visual metadata; what the ComfyUI canvas opens and edits.
  Muted/bypassed nodes are preserved (`_meta.mode`); Get/Set virtual-wire
  nodes keep their titles for tracing data flow.
- A frontend-format file saved without its layout (a bare API-format save) is
  not canvas-editable — it loads blank and tempts everyone into rebuilding
  what already exists. **On this rig the frontend-format file is the source of
  truth** (the operator skill's topology rule): keep every workflow
  canvas-editable; comfy-mcp converts to API internally when running or
  validating.

## Data types

| Type | Description | Common source |
|------|-------------|---------------|
| `MODEL` | Diffusion model weights | CheckpointLoaderSimple (output 0) |
| `CLIP` | Text encoder | CheckpointLoaderSimple (output 1) |
| `VAE` | Variational autoencoder | CheckpointLoaderSimple (output 2) |
| `CONDITIONING` | Encoded prompt | CLIPTextEncode (output 0) |
| `LATENT` | Latent-space tensor | EmptyLatentImage, KSampler, VAEEncode |
| `IMAGE` | Pixel image tensor (BHWC) | VAEDecode, LoadImage, SaveImage |
| `MASK` | Single-channel mask | LoadImage (output 1) |
| `UPSCALE_MODEL` | Upscaling model | UpscaleModelLoader |

## Standard pipeline patterns

### Text-to-image (txt2img)

```
CheckpointLoaderSimple → MODEL, CLIP, VAE
  ├─ CLIP → CLIPTextEncode (positive) → CONDITIONING
  ├─ CLIP → CLIPTextEncode (negative) → CONDITIONING
EmptyLatentImage → LATENT
KSampler (model, positive, negative, latent_image) → LATENT
VAEDecode (samples, vae) → IMAGE
SaveImage (images)
```
Typical IDs: 1=Checkpoint, 2=Positive, 3=Negative, 4=EmptyLatent, 5=KSampler,
6=VAEDecode, 7=SaveImage.

### Image-to-image (img2img)

Same as txt2img but replace `EmptyLatentImage` with
`LoadImage → IMAGE → VAEEncode (pixels, vae) → LATENT → KSampler.latent_image`.
`KSampler.denoise` 0.5–0.8 (lower = closer to the input image).

### Upscale

```
LoadImage → IMAGE
UpscaleModelLoader → UPSCALE_MODEL
ImageUpscaleWithModel (upscale_model, image) → IMAGE
SaveImage (images)
```

### Inpaint

```
LoadImage (image) → IMAGE → VAEEncode → LATENT
LoadImage (mask) → MASK
SetLatentNoiseMask (samples, mask) → LATENT → KSampler.latent_image
```

## KSampler parameters

| Parameter | Type | Common values |
|-----------|------|---------------|
| `seed` | int | Any concrete int. On this rig `-1` is REJECTED (catalog min 0) — bake a seed and vary it per run; see the operator skill's pitfalls. |
| `steps` | int | 20 (standard), 4–8 (turbo/lightning models) |
| `cfg` | float | 7–8 (SD 1.5/SDXL), 1.0 (Flux), 3.5 (turbo), 1.0 (Krea 2 Turbo — see its model reference) |
| `sampler_name` | string | `"euler"`, `"euler_ancestral"`, `"dpmpp_2m"`, `"dpmpp_sde"`, `"er_sde"` |
| `scheduler` | string | `"normal"`, `"karras"`, `"sgm_uniform"`, `"simple"` |
| `denoise` | float | 1.0 (txt2img), 0.5–0.8 (img2img), 0.75–0.9 (inpaint) |

## Model sourcing (when a dependency is missing)

On this rig installs are **confirm-gated**: search and propose, then the user
decides — never install silently (operator skill guardrail). The recipes:

**HuggingFace** — preferred for official/base models (SDXL, Flux, SD 1.5).
Search: `https://huggingface.co/api/models?search=<query>`; download pages
resolve to `resolve/main/<file>` URLs. Via the toolset: `search_models` to
check what is already installed, `download_model` to fetch (confirm first),
`download(action="wait")` to track the transfer.

**CivitAI** — preferred for fine-tuned models, community checkpoints,
specialized LoRAs. When `CIVITAI_API_TOKEN` is in the environment:
- Search: `GET https://civitai.com/api/v1/models?query={query}&types=Checkpoint&sort=Most+Downloaded&limit=5`
- Details: `GET https://civitai.com/api/v1/models/{modelId}`
- Download: `GET https://civitai.com/api/download/models/{modelVersionId}?token={token}`

## Common mistakes to avoid

1. **Wrong connection format.** Use `["1", 0]`, not `[1, 0]` — node IDs are strings.
2. **Format confusion.** API format for execution; frontend format for editing
   and as the on-disk source of truth. They are not interchangeable.
3. **Missing VAE.** `CheckpointLoaderSimple` has three outputs:
   MODEL (0), CLIP (1), VAE (2) — easy to leave the VAE unwired.
4. **Wrong output index.** Check the node's outputs via the `nodes` tool
   (live `object_info`) before wiring to an index.
5. **Note/MarkdownNote text is not a slot.** Slots cover widget params only —
   see the operator skill's workflow-management §7 for the note-edit recipe.

## References

| Reference | Use when |
|-----------|----------|
| `references/common-nodes.md` | Inputs, outputs and defaults of every core node (loaders, encoders, latent ops, samplers, image ops, ControlNet, conditioning) |

## Related skills

Ported from `artokun/comfyui-mcp` `plugin/skills/comfyui-core` (MIT). The
original's MCP tool guide, async execution pattern and queue/restart semantics
were removed (they belong to a different MCP): execution on this rig is the
`comfyui-image-generation` skill's synchronous operator loop. The KSampler
seed row and the model-sourcing stance were adapted to this rig's rules.
