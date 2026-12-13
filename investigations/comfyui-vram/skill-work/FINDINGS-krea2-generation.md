# krea2-generation.md verification — pass 5

Scope: `references/krea2-generation.md` — model knowledge, checked only for
implementation drift and factual claims about the rig.

## Verified TRUE (kept)

- **All prerequisites re-verified present 2026-12-09** (was 2026-08-17):
  `diffusion_models/krea2/krea2_turbo_int8_convrot.safetensors` (~13.5 GB),
  `text_encoders/qwen3vl_4b_fp8_scaled.safetensors`,
  `vae/qwen_image_vae.safetensors`, custom nodes `ComfyUI-Krea2T-Enhancer`
  and `ComfyUI-Krea2Edit` — date refreshed in the file.
- Assets path matches `extra_model_paths.yaml`'s literal base_path (alias of
  /mnt/AI) — left spelled as the config authority.
- Run pointers consistent with the updated SKILL.md (locate → notes → slots →
  run; inline `launch_comfyui`).
- Load chain, Turbo recipe, enhancer/weighting knowledge, prompting
  specifics, realism caveats — model knowledge, out of implementation scope.
- `prompt_no_outputs` HTTP 400 pitfall — matches ComfyUI behavior.
- Frontmatter of knowledge: correctly routes craft to `prompting.md`,
  operator pitfalls to `conventions.md`, per-workflow quirks to MarkdownNotes.

## Fixed

1. **Path 1 (`Krea2ImageNode`, cloud partner node) + its pitfall**: auth
   (`auth_login`/`auth_status`) is curated out of the agent toolset, so this
   path is unavailable — both mentions now say so ("do not build graphs
   around it"), rather than leaving it as a merely discouraged option.

## Deliberately NOT touched

- All model-behavior content (recipe, prompting table, realism caveats) —
  empirical knowledge, no implementation coupling.
