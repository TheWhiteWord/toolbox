# Stage 3: Instruct Composition

## Hard Bans

- Do NOT write more than one sentence.
- Do NOT fall below 25 words or exceed 50 words.
- Do NOT include markdown, quotes, bullet points, or script dialogue.
- Do NOT read Stage 4 script guides or `templates/voice-card.md`.

## Ordered Moves

1. Read `02-character-spec.md` and extract the strongest vocal anchors from `CORE`, the 8 `VOICE QUALITIES`, and conditional `CONTEXT`/`EMOTION`.
2. Compose a single plain-text sentence combining:
   - Speaker identity (age, gender, core presence)
   - Voice sound (pitch, timbre, texture, resonance)
   - Delivery (pace, rhythm, articulation, volume)
   - Role/emotion cue (only if enabled in Stage 2)
3. Count the words strictly (whitespace-delimited).
4. Trim filler or tighten descriptors until the word count is between 25 and 50 inclusive.
5. Write `03-instruct.md` using `templates/instruct.md`.

## Exit Test

`03-instruct.md` contains exactly 1 plain-text sentence, 25-50 words inclusive, grounded strictly in `02-character-spec.md`.
