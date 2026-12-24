# Stage 2: Character & Voice Spec

## Hard Bans

- Do NOT read `instruct-rules.md`, script guides, or `templates/voice-card.md`.
- Do NOT write an `instruct` sentence or spoken script text.
- Do NOT exceed 3 emotions in `EMOTION`.
- Do NOT introduce contradictions between age, gender, race, voice qualities, and identity.

## Ordered Moves

1. Lock **Section 1 (`## 1. CORE`)**: define `gender`, `age`, and `race` (preserve any seed details from `01-intake-locked.md`).
2. Lock **Section 2 (`## 2. VOICE QUALITIES`)**: define all 8 qualities concisely and coherently:
   - `pitch`, `timbre`, `resonance`, `texture`, `pace`, `rhythm`, `volume`, `articulation`
3. Lock **Section 3 (`## 3. IDENTITY`)**: list exactly 10 distinct character traits and write a summary of 50 words or fewer.
4. Lock **Section 4 (`## 4. CONTEXT & EMOTION`)**:
   - If `with_context` is `yes`, specify setting, listener relationship, and immediate stakes. Otherwise write `none`.
   - If `with_emotion` is `yes`, list 1 to 3 compatible emotions (never more than 3) with brief physical cues. Otherwise write `none`.
5. Verify internal consistency across all 4 sections before completing the checklist.

## Exit Test

All 4 numbered sections (`## 1.` to `## 4.`) are complete, `IDENTITY` has exactly 10 traits and a <=50-word summary, `EMOTION` has <=3 entries, and zero contradictions exist.
