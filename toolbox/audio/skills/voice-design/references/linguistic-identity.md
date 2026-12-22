# Linguistic identity — ten traits + optional summary

The identity describes how this person uses language: word choice,
register, directness, expressiveness, fluency, sentence habits, verbal
habits, humour, communication style, and social adaptation. It is a
profile for the script writer, not a script and not a voice description.

Do not include acoustic terms (pitch, timbre, resonance, texture, pace,
rhythm, intonation, articulation, register, breathy, raspy, gravelly,
nasal, chest-forward, vocal) — those belong to the description. Do not
include script lines, first-person narration, quoted speech, or stage
directions. Do not modify the description.

## The ten traits

| Trait | What it controls | Concrete examples | Avoid / contradiction notes |
|---|---|---|---|
| `vocabulary` | Word choice, complexity, preferred expressions | "plain Anglo-Saxon words, occasional Latinate terms, no jargon"; "jargon-heavy professional terms with everyday glosses"; "poetic/metaphorical diction" | Bare "complex" or "simple"; mixing registers with no reason; jargon the character wouldn't use |
| `formality` | Formal, neutral, casual, colloquial | "contracts common, no slang"; "formal, full sentences, no contractions"; "colloquial, slang where natural" | "formal" + heavy slang; "casual" + stiff ceremonial prose; a register that contradicts the setting |
| `directness` | Blunt, diplomatic, evasive, explanatory | "states it plainly, softens with 'I might be wrong'"; "hedges and defers"; "explains before answering" | "blunt" + "highly diplomatic" with no condition; social adaptation should explain any shift by listener |
| `expressiveness` | Restrained, animated, understated, emphatic | "understated, few intensifiers"; "animated, frequent emphasis"; "restrained, with occasional bursts" | "animated" + "fully restrained" contradiction; emotion announced in the identity rather than left for the script |
| `fluency` | Measured, fluent, hesitant, self-correcting | "fluent, rare self-correction"; "measured, occasional pauses"; "hesitant, restarts sentences" | "fluent" + constant hesitation; hesitation as a gimmick; use sparingly and purposefully |
| `sentence_habits` | Short, elaborate, fragmented, meandering | "mostly short, some long"; "elaborate nested clauses"; "fragmented, staccato"; "meandering with digressions" | "short" + "highly elaborate" with no pattern; a mix is fine if described; avoid uniform sentence length |
| `verbal_habits` | Fillers, recurring expressions, rhetorical questions | "occasional 'well'/'I mean'"; "recurring 'the thing is'"; "rhetorical questions occasionally"; "none" | Turning a trait into a repetitive tic; use fillers/selectively, never as decoration |
| `humour` | Dry, sarcastic, playful, dark, absent | "dry, occasional"; "sarcastic under stress"; "playful, light"; "dark, situational"; "absent" | "absent" + "jokey"; sarcasm vs playful confused; humour that clashes with context/emotion |
| `communication_style` | Analytical, narrative, emotional, pragmatic | "analytical, examples and comparisons"; "narrative, scenes and sequence"; "emotional, feeling-first"; "pragmatic, problem-solution" | Equal 50/50 mixing of all four; pick a dominant style with secondary notes; emotional style should not announce emotions |
| `social_adaptation` | How speech changes depending on the listener | "more direct with peers, more measured with authority"; "same register with everyone"; "warmer with family, more formal at work" | A single fixed register when adaptation is implied; contradictory rules without conditions; ignoring the use case's listener |

Optional `summary`: one sentence, ≤30 words, consistent with the traits.
The ten traits are required; the summary is optional/recommended. If the
summary is absent, that is not a failure when all ten traits are complete.

## Fill-in template

```json
{
  "vocabulary": "word choice, complexity, preferred expressions",
  "formality": "formal / neutral / casual / colloquial, with one example",
  "directness": "blunt / diplomatic / evasive / explanatory, with one example",
  "expressiveness": "restrained / animated / understated / emphatic, with one example",
  "fluency": "measured / fluent / hesitant / self-correcting, with one example",
  "sentence_habits": "short / elaborate / fragmented / meandering, with one example",
  "verbal_habits": "fillers, recurring expressions, rhetorical questions, or none",
  "humour": "dry / sarcastic / playful / dark / absent, with one example",
  "communication_style": "analytical / narrative / emotional / pragmatic, with one example",
  "social_adaptation": "how speech changes with the listener, with one example",
  "summary"?: "one sentence, ≤30 words"
}
```

Prose pattern for consistency:

> This person [vocabulary], [formality], [directness], [expressiveness],
> [fluency], [sentence_habits], [verbal_habits], [humour],
> [communication_style], and [social_adaptation].

Use the JSON when the downstream tool needs a fragment; use the prose
pattern when checking that the ten values tell one coherent person. Every
value should be a short behavioral phrase (roughly 8–30 words), not a
paragraph and not a bare label ("complex", "nice", "dynamic", "good",
"strong", "weak"). Placeholders (`unknown`, `n/a`, `same as description`,
empty strings) are invalid.

## Dominant persona and consistency

Choose one dominant communication style and one dominant humour register;
let secondary traits support it. A 50/50 mix of analytical/narrative/
emotional/pragmatic is a signal to rebalance, not a richer profile.

The identity must agree with the description (who/context/emotion) and the
type/use_case/length:

- `quality`: a coherent general persona; no context/emotion constraints.
- `with_context`: vocabulary, directness, communication style, and social
  adaptation should fit the context's role/setting; the identity helps
  the script embody the context without stating it.
- `with_emotion`: expressiveness, fluency, and verbal habits should leave
  room for the static or progressive emotion. The identity must not label
  or announce the emotion; it enables the script to express it.
- `both`: both constraints apply; context motivates the emotional
  delivery, and the language profile supports it.
- `conversational`: natural interlocutor speech; directness and social
  adaptation matter most; vocabulary/formality should feel spoken.
- `monologue`: elaborated sentence habits, rhetorical questions,
  self-correction, and a dominant communication style (analytical or
  narrative often fit); the speaker can address an implied listener
  occasionally.
- `reading`: the script step is replaced by a bundled passage, so this
  step is **skipped by default**. If generated anyway, favor
  narrative/analytical style and narration-appropriate formality, and mark
  `used_by_script: false` in workflow meta (not inside the identity object).
- Length does not shape the identity: the traits stay length-independent;
  the script step combines identity + length. Do not pad traits with
  length-based qualifiers.

Resolve contradiction pairs:

- formal ↔ colloquial/slangy (unless a conditioned social-adaptation rule);
- blunt ↔ diplomatic/evasive (unless conditioned by listener/context);
- animated ↔ fully restrained (unless "occasional bursts");
- fluent ↔ constant hesitation (unless "rare self-correction");
- short ↔ highly elaborate (unless a described mix);
- humour absent ↔ jokey/playful;
- analytical/narrative/emotional/pragmatic as equal co-dominants.

If a caller `linguistic_instruction` conflicts with the description, the
instruction wins for that trait and report a `conflicts` note (trait,
description value, instruction value); do not rewrite the description. If
the identity conflicts with the description, flag the trait and the
description value; do not silently resolve it.

## Output shape

```json
{
  "vocabulary": "...",
  "formality": "...",
  "directness": "...",
  "expressiveness": "...",
  "fluency": "...",
  "sentence_habits": "...",
  "verbal_habits": "...",
  "humour": "...",
  "communication_style": "...",
  "social_adaptation": "...",
  "summary"?: "..."
}
```

Exactly these ten keys, plus optional `summary`; no extra keys. The
workflow may also carry `request`, `description`, `script`, and `meta`.
For `reading`, an explicitly requested identity is still the ten traits;
record `used_by_script: false` in meta and say it is not used by the
script step.

## Shared checklist

1. Completeness — all ten traits present, non-empty, no placeholders.
2. Concreteness — each value is a behavioral phrase, not a bare abstract
   label; evaluative terms are anchored.
3. Dominant persona — one clear dominant communication style/humour
   register; secondary traits support it; no equal 50/50 mixing.
4. Consistency — traits agree with each other and with the description
   (who/context/emotion); use_case/type guidance respected; no
   contradiction pairs.
5. No script — no lines, first-person narration, quoted speech, or stage
   directions.
6. No acoustics — no pitch/timbre/resonance/texture/pace/rhythm/
   intonation/articulation terms; those belong to the description.
7. Description untouched — the skill/agent does not rewrite it; any
   conflict is reported, not silently resolved.
8. Length independence — the traits do not encode short/medium/long
   padding; length is left to the script step.
9. Reading policy — skipped by default, or generated and marked
   `used_by_script: false`.
10. Summary (optional) — one sentence, ≤30 words, consistent with the
    traits; absence is not a failure if the ten traits are complete.

## Revision contract

A revision targets specific traits (`humour`, `sentence_habits`, ...) or
the whole identity, with the full JSON, the original inputs, and the
flagged issues.

- **Trait-level:** change only the flagged trait(s), preserve the other
  nine and the description; re-run the self-check; return the full
  identity.
- **Whole-identity:** regenerate with the same constraints/description,
  but do not silently change the description; report conflicts.
- If the description is revised, re-check the identity for consistency and
  re-run only affected traits; the script re-runs against the new pair.
- Minimal edits: fix the flagged trait, not the whole persona.

Report the ten traits (or the JSON object), the optional summary, any
conflicts/assumptions, and the locked type/use_case/length; wait for the
go-ahead to script.