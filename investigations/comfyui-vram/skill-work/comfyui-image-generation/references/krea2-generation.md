# Krea 2 (Turbo) — model reference (this rig)

MODEL REFERENCE only: how Krea 2 behaves on this machine and how its graph is
wired. It is NOT a "how to run" guide — locate the workflow on disk
(`BASE/IMAGE/KREA/*`), read its notes (`list_workflow_notes`), set slots
(`set_workflow_slot`), and run via `run_workflow` (see SKILL.md operator loop and
`references/workflow-management.md`). Per-workflow operational reminders belong in
the workflow's MarkdownNote nodes.

Krea 2 Medium Turbo is the local model on this machine. It is **NOT** the
FLUX.1-Krea "Dev" blueprint (that uses `clip_l` + `t5xxl`, which are NOT
installed here). It is a custom "text-fusion" architecture loaded via native
Krea2 support + the `ComfyUI-Krea2T-Enhancer` and `ComfyUI-Krea2Edit` custom
nodes.

Generic ComfyUI mechanics (REST/WS API, hardware check) live in the preinstalled
`comfyui` skill — load it, do not duplicate here.

## Which "Krea 2" is this?

Three different entry points — NOT interchangeable:

1. **Cloud partner node** `Krea2ImageNode` (category `partner/image/Krea`) — calls
   Krea's hosted API, needs `comfy_org` auth, picks model by name. Simple but cloud + creds.
   Account auth is NOT in the agent toolset (curated out) — treat this path as unavailable
   and do not build graphs around it.
2. **Stock FLUX.1-Krea Dev blueprint** — uses `clip_l` + `t5xxl` text encoders; those
   are NOT installed on this rig, so this blueprint fails here.
3. **Local Krea 2 Turbo model** `krea2/krea2_turbo_int8_convrot.safetensors` — a custom
   "text-fusion" diffusion architecture with a **Qwen3-VL LLM text encoder**. This is the
   educational full-pipeline path and what we run offline (here: Medium Turbo).

Always confirm which one. For local/offline, use path 3.

## Prerequisites (verified present 2026-12-09)

- ComfyUI server up on `http://127.0.0.1:8188` (portable install).
- Model:        `diffusion_models/krea2/krea2_turbo_int8_convrot.safetensors`
- Text encoder: `text_encoders/qwen3vl_4b_fp8_scaled.safetensors` (load with CLIPLoader `type=krea2`)
- VAE:          `vae/qwen_image_vae.safetensors`
- Custom nodes: `ComfyUI-Krea2T-Enhancer`, `ComfyUI-Krea2Edit`

Assets live under `/media/theww/AI/Models/Diffusion/` (wired via
`extra_model_paths.yaml`); combo strings include the subfolder (`krea2/...`).

## Verified load chain (API-format nodes)

| Node | class_type | key inputs |
|------|-----------|-----------|
| diffusion model | `UNETLoader` | `unet_name="krea2/krea2_turbo_int8_convrot.safetensors"`, `weight_dtype="default"` |
| text encoder | `CLIPLoader` | `clip_name="qwen3vl_4b_fp8_scaled.safetensors"`, `type="krea2"` |
| vae | `VAELoader` | `vae_name="qwen_image_vae.safetensors"` |
| prompt | `CLIPTextEncode` | `clip`←CLIPLoader, `text`=prompt |
| negative | `ConditioningZeroOut` | `conditioning`←CLIPTextEncode (Krea2 ignores negatives; feed zeroed) |
| enhancer patch | `ComfyUI-Krea2T-Enhancer` | `model`←UNETLoader, `enabled=true`, `strength=0.1`, `debug=false` |
| latent | `EmptySD3LatentImage` | `width`,`height` (1024² default), `batch_size=1` |
| sampler | `KSampler` | see Turbo settings below |
| decode | `VAEDecode` | `samples`←KSampler, `vae`←VAELoader |
| save | `SaveImage` | `images`←VAEDecode, `filename_prefix="Krea2"` (terminator only — see conventions.md dup fix) |

## Turbo sampler settings (the working recipe)

- `steps: 8`
- `cfg: 1.0`   (Turbo is trained near CFG 1; a real negative is not needed)
- `sampler_name: "er_sde"`
- `scheduler: "simple"`
- `denoise: 1.0`
- `seed`: any int ≥ 0; **bake a concrete default (e.g. `0`) — `-1` is rejected on this
  rig** (see General pitfalls in `conventions.md`). Vary per run via slot-set.

Non-Turbo Krea 2 weights would use more steps; the `_turbo_` file is tuned for ~8.

## Running it (pointer, not steps)

Locate the workflow on disk (`BASE/IMAGE/KREA/*`), read its notes, set the prompt
slot, and run via `run_workflow` — full procedure in SKILL.md operator loop and
`references/workflow-management.md`. The server must be up (start with inline `launch_comfyui`).

## Prompt-related graph controls

These are **generation knobs**, not prompt syntax. They shape adherence / style
without changing the prompt text. (Krea-2's prompt *behavior* — no weight syntax,
no negative, CFG≈1 — is in the "Krea-2 prompting specifics" section below; prompt
*craft* is in `prompting.md`.)

### Enhancer `strength` (adherence, not CFG)

`ComfyUI-Krea2T-Enhancer` `strength` is a prompt-adherence boost:

- `0.0` disables the patch.
- `0.1` is a light, safe default (used in the canonical workflow).
- Range `0.1`–`1.0`; it is NOT CFG — raising it does not oversaturate the way
  high CFG would. If the image drifts from the prompt, nudge `strength` up before
  touching CFG.
- `ComfyUI-Krea2T-Enhancer` (strength only) vs `Krea2T-Enhancer-Advanced` (adds
  `text_scale`) — start with the simple one at 0.1.

### Per-token weighting — `Krea2PromptWeight`

Because `(word:1.2)` is ignored by the LLM encoder, weight tokens with this node:

- Requires sampler **CFG = 1.0** (it is designed for that regime).
- `strength` compounds over 28 blocks.
- **Removal** (weight < 0) is reliable; **emphasis** (weight > 1) is looser.
- Use for "less of X" / "more of Y" without re-prompting.

### Other Krea2 nodes (available, not in the txt2img template)

- `Krea2StyleReferenceNode` — image + strength, can chain (style transfer).
- `Krea2EditModelPatch` + `Krea2EditGroundedEncode` — in-context edit (img2img);
  see the Krea2Edit custom-node workflows. Not part of the baseline txt2img graph.

## Krea-2 prompting specifics

The *craft* of writing a good prompt (subject → appearance → composition →
lighting → aesthetic) is model-agnostic and lives in `prompting.md` — read that
first. Krea 2's **Qwen3-VL LLM text encoder** changes only a few habits:

| Habit (standard models) | Krea 2 reality |
|--------------------------|----------------|
| `(word:1.2)` weight syntax | **Ignored** by the LLM encoder — parentheses do nothing. |
| Strong negative prompt | **No meaningful negative** — zero it out (`ConditioningZeroOut`). A real negative can degrade output. |
| High CFG for adherence | **CFG ≈ 1.0** always (Turbo). Adherence is driven by the **Enhancer `strength`**, not CFG. |
| Short keyword tags | Reads **natural-language, descriptive** prompts well. Write like a sentence (see `prompting.md`). |

**Recipe:** write a natural-language prompt per `prompting.md` → leave the
negative empty / zeroed → keep CFG = 1.0, Enhancer `strength = 0.1` (raise to
~0.3–0.5 if the image drifts) → generate, show inline, iterate on the **prompt
wording** + Enhancer `strength`. Avoid token-weight hacks — they don't apply.

### Realism caveat (verified 2026-08-17)

Krea-2 **Turbo** produces a clean, idealised, "cinematic" look by training — not a
real-camera capture. Three prompt experiments (each verified via a vision check)
established:

- **Prompt ordering does not change realism.** Putting the medium
  (`Photorealistic landscape photography`) first vs last made no visible
  difference. Lead with the medium as a convention, but don't expect it to alter fidelity.
- **Photographic metadata helps texture, not authenticity.** Enriching the
  medium line with camera body + lens + film stock + grain
  (e.g. `shot on a Canon EOS R5 with a 24-70mm f/2.8L at 35mm, Kodak Portra 400
  film emulation, subtle film grain`) reliably adds *visible grain* and slightly
  breaks the perfect mirror-water, but the result still reads as a high-end AI
  render (sculpted rocks, repetitive tree lines, painterly mist remain).
- **Takeaway:** for a photographic result, always enrich the medium line with
  specific camera/lens/film/grain — it is the better default. But set expectations:
  Turbo will not pass as a real photograph. Use Enhancer `strength` for adherence, not realism.

## Pitfalls

Model-behavior pitfalls only (operator/generation pitfalls: `conventions.md`;
per-workflow quirks: that workflow's MarkdownNote).

- **Don't reuse the FLUX.1-Krea Dev blueprint** — its `clip_l`/`t5xxl` encoders aren't installed.
- **Don't feed a real negative prompt** — Krea 2 has no meaningful negative; zero it out.
- **CFG must be ~1 for Turbo** — high CFG oversaturates.
- **Enhancer `strength` is small** (0.1–1.0); a prompt-adherence boost, not a CFG.
  `ComfyUI-Krea2T-Enhancer` (strength only) vs `Krea2T-Enhancer-Advanced` (adds
  `text_scale`) — start with the simple one at 0.1.
- **`prompt_no_outputs` HTTP 400:** the API rejects a graph with no terminal node.
  Keep a `SaveImage` as terminator even though you capture the image yourself.
- **`Krea2ImageNode`** (partner API node) calls Krea's hosted service and needs
  `comfy_org` auth — NOT the local pipeline described here, and auth is not in the
  agent toolset: unavailable, do not build around it.
