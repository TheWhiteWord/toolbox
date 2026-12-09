"""Task registry — the single source of truth for curated vision tasks.

Each task: the agent-facing one-liner (``description``), the model-facing
prompt (``prompt``), and the sampling defaults the caller never sees
(``thinking``, ``max_tokens``).

Prompts ported from the vault vision-understanding templates (proven
2026-08, in live character/setting/style/OCR work). Add a task = one dict
entry; the tool schema regenerates from this registry.
"""

TASKS: dict[str, dict] = {
    "character_sheet": {
        "description": "Structured character reference sheet (face, hair, build, clothing, marks).",
        "thinking": False,
        "max_tokens": 2048,
        "prompt": """Produce a complete character reference sheet for this character.

Content rules:
- Describe what is visible. Grounded impressions (demeanor, attitude, styling intent) are welcome — keep them short and tied to what the image shows.
- Do not invent details you cannot see; if something is cropped or unclear, say so explicitly.
- Characterize each attribute ONCE: no synonym stacking ("adolescent to young adult" → pick one), no double evidence ("leather-like appearance, with a low heel or flat sole" → one characterization suffices).
- No justification asides ("consistent with hair color", "typical of anime styling") — state the observation, not why you made it.
- State absences only where a field below demands it ("Distinguishing marks: none visible"), and only once — do not enumerate absent items per body part.
- Be concrete with every color and shape ("dark-ish" is not a color).

Cover, in this order:
1. Apparent age range and gender presentation
2. Overall demeanor/first impression (one line, grounded in the image)
3. Face: shape, distinguishing features
4. Eyes: color, shape; eyebrows: color, shape
5. Hair: color, length, style, texture
6. Skin tone
7. Body build and posture
8. Clothing inventory head-to-toe: each garment's type, color, material, fit
9. Accessories (jewelry, glasses, bags, etc.)
10. Distinguishing marks or features, or "none visible"

Format as a structured reference sheet with those headings. Factual, complete, tight — no commentary beyond what the fields ask for.""",
    },
    "setting_document": {
        "description": "Structured location/setting document for generation continuity.",
        "thinking": False,
        "max_tokens": 2048,
        "prompt": """Document this setting for generation continuity.

Content rules:
- Describe what is visible. Grounded impressions (era feel, traces of use, design language) are welcome — keep them short and tied to what the image shows.
- Do not invent details; mark cropped or unclear areas explicitly.
- State each observation ONCE: no synonym stacking, no double evidence, no justification asides ("which suggests...", "typical of...").
- Atmosphere appears exactly once, as the closing line — do not sprinkle mood adjectives through other fields.
- Spatial relations must be relative and specific ("left of the window", not "nearby").

Cover, in this order:
1. Location type (one line)
2. Spatial layout: what is where — foreground/midground/background, or left-to-right for interiors
3. Architectural/structural features
4. Props and furniture inventory: item, color, material if visible
5. Lighting: source, direction, hard/soft, warm/cool
6. Time of day and era indicators
7. Atmosphere (one line)

Format as a structured setting document with those headings. Factual, complete, tight.""",
    },
    "style_block": {
        "description": "Compact visual-style block (palette, lighting, texture) for generation prompts.",
        "thinking": True,
        "max_tokens": 1024,
        "prompt": """Analyze this image for VISUAL STYLE ONLY — ignore subject content entirely. Do not mention people, objects, or actions.

Extract:
- Aesthetic genre
- Color palette: dominant colors by name, saturation level, grading
- Lighting: hard/soft, direction, contrast ratio
- Contrast and tonal curve
- Texture and grain characteristics (only if actually visible)
- Lens/camera feel if discernible: depth of field, focal character
- Composition tendencies
- Rendering class: photographic / illustrated / CG

Output a single compact comma-separated style block suitable as a prefix for image/video generation prompts. Every term must be concrete enough to act on ("high contrast, deep blacks", not "dramatic look"). No preamble, no explanation — the block only.""",
    },
    "ocr_transcribe": {
        "description": "Exact transcription of all visible text, structure preserved.",
        "thinking": False,
        "max_tokens": 2048,
        "prompt": """Transcribe ALL text visible in this image exactly as written.

Rules:
- Preserve structure: line breaks, headings, list numbering, layout order.
- If any word or run is too small, stylized, or degraded to read with certainty, write [illegible] in its place — never guess.
- Transcribe only text that is actually printed/shown; do not expand abbreviations or add context not present.
- Note placement (top-left, caption, poster credit block) only where it aids structure; do not describe fonts or styling unless asked.""",
    },
    "continuity_check": {
        "description": "Continuity verification between shots: placement, costume, props.",
        "thinking": True,
        "max_tokens": 2048,
        "prompt": """Compare these images for continuity: they are meant to depict the same subject, scene, or setup at different moments.

Report ONLY differences that break continuity, in a checklist:
- Placement: object positions, blocking, what is where relative to fixed landmarks
- Costume and grooming: garments, accessories, hair, makeup state
- Props: presence/absence, state, position
- Environment: set dressing, lighting direction, time-of-day cues

Rules:
- Describe each difference once, concretely (name the object, the image where it changes, and what changed).
- Do not list things that match — only breaks.
- If everything is consistent, output exactly: "Continuity: consistent." plus any near-breaks worth the director's eye (one line each).""",
    },
}
