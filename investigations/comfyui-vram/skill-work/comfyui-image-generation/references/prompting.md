# Prompting (model-agnostic craft)

How to *write* a good text-to-image prompt, independent of model. Model-specific
behavior (e.g. Krea-2's Qwen3-VL quirks) lives in the model's reference under `references/models/`. Write
flowing natural language, not keyword lists — models with strong language
understanding parse prompts as text, not weighted token bags.

## What a complete prompt covers (and the order to think in)

1. **Subject, pose & action** — the main subject(s), exact pose, body language,
   gaze, facial expression, and what they are doing. If the face is obscured,
   say what obscures it and why.
2. **Appearance, clothing & textures** — specific garments, fabrics (denim, silk,
   leather, knit), patterns, fit (tailored, oversized, flared), wear/condition,
   footwear, accessories, and how materials catch light. Hair style, texture,
   movement.
3. **Props, materials & details** — every significant object with precise
   material qualities (quilted leather, brushed metal, weathered wood, glossy
   ceramic) and how light interacts with each surface.
4. **Composition, framing & perspective** — shot type (full-body, medium
   close-up, wide), camera angle (eye-level, low, high, Dutch tilt), framing,
   depth of field, focus, negative space, leading lines, balance, and spatial
   relationships between elements.
5. **Environment & background** — setting, architecture, surface textures,
   spatial depth, and overall atmosphere.
6. **Lighting, color & atmosphere** — lighting quality and direction (soft
   diffused window light, golden-hour side light, dramatic rim light), shadows,
   highlights, color palette and harmony (muted earth tones, vibrant accents,
   cool desaturated, warm filmic), contrast, and the emotional mood.
7. **Aesthetic & medium** — the apparent medium or style (photorealistic
   photography, digital painting, cinematic still, editorial fashion, concept
   art) woven in as natural direction, not a restrictive tag.

## Structure

One or two cohesive flowing paragraphs that walk through the list above:

```
[Subject + pose/action] → [Appearance, clothing & details] → [Props & materials]
→ [Composition, framing & perspective] → [Environment & background]
→ [Lighting, color palette & mood] → [Overall aesthetic & medium]
```

Start **directly** with the subject. Never open with meta phrases
("In this image…", "The photo shows…").

## Transcribe any text in the image

If legible text, signage, labels, or typography appears, transcribe it accurately
and enclose the exact content in double quotes (e.g. a storefront sign that reads
"OPEN LATE").

## Example

> A dynamic low-angle medium shot of a young East Asian woman with short choppy
> platinum blonde hair and heavy bangs, looking back over her bare shoulder with a
> playful expression, lips slightly pursed. She wears a structured black
> architectural top with thin straps and a protruding bust detail, delicate gold
> hoop earrings, warm skin tones, one hand resting on her hip. Solid striking
> crimson background, soft directional studio lighting casting gentle shadows on
> her face and shoulders, shallow depth of field keeping her features sharp
> against a clean bold backdrop. Cinematic color grading, high-fashion editorial
> photography, refined textures and masterful composition.

## Use with the pipeline

1. Draft the prompt following the 7 dimensions above, in natural language.
2. Check the per-model file for any syntax the model ignores or requires
   (e.g. Krea-2 ignores weight syntax and wants no negative).
3. Run, show inline, then iterate on the prompt wording (and, for Krea-2, the
   Enhancer `strength`) rather than on token-weight hacks.
