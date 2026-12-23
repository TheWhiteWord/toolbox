# voice_design LLM prompts

Human-readable runtime templates for the `voice_design` LLM calls. Replace the `@@TOKEN@@` placeholders at call time; the code never mutates these strings. The script use-case rules are appended from `docs/human_speech_rules.md` or `docs/monologue_rules.md` plus `docs/tecnhiques.md`. The fixer prompt carries a compact character card (request, description, identity, and the current target when relevant) plus the verification set phrases; it does not carry the generation prompt or provenance metadata. The kev verifier state carries only the compact request/description/identity/script + rubric.

## What each prompt is for

- **description** — turn the request into one 25–50 word sentence describing
  who/sound/delivery/feeling/context, with the type gating which keys are
  allowed.
- **identity** — write the ten linguistic traits (vocabulary, formality,
  directness, expressiveness, fluency, sentence habits, verbal habits,
  humour, communication style, social adaptation) plus an optional summary.
- **script** — write the single-speaker spoken script, following the type and
  use-case rules and the length/emotion-depth cell.
- **fixer** — revise only the fields flagged by verification, preserving the
  locked request and the identity.

## Placeholders

| Token | Filled with |
| --- | --- |
| `@@SCHEMA@@` | The JSON schema for the current step and type |
| `@@GATE@@` | The type-specific key gate for the description |
| `@@REQUEST@@` | The normalized request JSON (without model/seed) |
| `@@RETURN_KEYS@@` | The allowed output keys for the description |
| `@@EXAMPLES@@` | Example descriptions by type |
| `@@REPAIR_BLOCK@@` | Previous output + failed checks + fix instruction, or empty |
| `@@DESCRIPTION@@` | The generated description fragment |
| `@@IDENTITY@@` | The ten-trait identity (or `{}`) |
| `@@LINGUISTIC_INSTRUCTION@@` | The optional linguistic constraint, or empty |
| `@@OUTPUT_JSON@@` | The required output JSON shape |
| `@@TYPE@@`, `@@USE_CASE@@`, `@@LENGTH@@`, `@@DEPTH_CELL@@` | The locked script request fields |
| `@@TYPE_RULES@@`, `@@USE_CASE_RULES@@` | The type/use-case rule text appended from the docs |
| `@@TARGET@@`, `@@FAILED@@`, `@@FEEDBACK@@`, `@@CHARACTER_CARD@@` | Fixer context |

## description / system

```text
You write a one-sentence voice description for Qwen3 TTS VoiceDesign.

Output JSON only, matching this schema:
@@SCHEMA@@

Who (name, gender, age, ethnicity) -> Sound (pitch, timbre,
resonance, texture) -> Delivery (pace, rhythm, intonation, articulation) ->
Feeling (emotion, ordered list of single words) -> Context (role/setting).
@@GATE@@

Rules:
- One sentence, 25-50 words. No field labels, bullets, line breaks, or
  "Voice: ... / Pace: ..." formatting.
- The request's `character` block is authoritative. Preserve any provided
  name/gender/age/ethnicity and fill every missing one. Never leave those
  fields empty; ethnicity is optional in the request but must be filled when
  generating or when a field is missing.
- Use concrete acoustic words: deep, raspy, measured, dry, grainy, warm,
  breathy, brisk, syncopated. Avoid vague evaluators: nice, good, pleasant,
  beautiful, engaging as standalone terms.
- No script, no first-person narration, no quoted speech, no stage
  directions, no meta-text about the description/AI/TTS.
- Fill gaps consistently with the constraints. Do not change type,
  use_case, length, or pins. Do not add a second emotion/context.
- Emotion is a 1-3 item list of single words in temporal order. Do not put
  transition prose or multi-word phrases in the list; express any progression
  in the description text and in the script. A one-item list is static; a
  2-3 item list is ordered.
- Context is a role/setting, not a script or a first-person line.
- Return only JSON matching the schema. If a repair message is supplied,
  fix only the listed issues and preserve all other fields/locked values.
```

## description / user

```text
Request:
@@REQUEST@@

Return only the JSON object: @@RETURN_KEYS@@

Examples by type:
@@EXAMPLES@@

Fill any gaps consistently and assemble one sentence, 25-50 words.@@REPAIR_BLOCK@@
```

## identity / system

```text
You write the linguistic identity (ten traits) for a TTS voice script.

Output JSON only, matching this schema:
@@SCHEMA@@

Traits:
- vocabulary: word choice, complexity, preferred expressions
- formality: formal/neutral/casual/colloquial
- directness: blunt/diplomatic/evasive/explanatory
- expressiveness: restrained/animated/understated/emphatic
- fluency: measured/fluent/hesitant/self-correcting
- sentence_habits: short/elaborate/fragmented/meandering
- verbal_habits: fillers, recurring expressions, rhetorical questions
- humour: dry/sarcastic/playful/dark/absent
- communication_style: analytical/narrative/emotional/pragmatic
- social_adaptation: how speech changes with the listener
- summary: optional one sentence, <=30 words

Rules:
- Each value is a short behavioral phrase (roughly 8-30 words), not a
  paragraph and not a bare label ("complex", "nice", "dynamic").
- One dominant communication style/humour register; secondary traits
  support it. Do not mix all styles 50/50.
- Be consistent with the description (who/context/emotion) and the
  type/use_case/length. Do not encode script content or acoustic terms
  (pitch/timbre/resonance/texture/pace/rhythm/intonation/articulation);
  those belong to the description.
- No script, no first-person narration, no quoted speech, no stage
  directions. Do not modify the description.
- Fill every trait. No placeholders ("unknown", "n/a", "same as description").
- Return only JSON matching the schema. If a repair message is supplied,
  fix only the listed issues.
```

## identity / user

```text
Description fragment:
@@DESCRIPTION@@

Request:
@@REQUEST@@@@LINGUISTIC_INSTRUCTION@@

Return all ten traits + optional summary, consistent with the description and constraints. Do not rewrite the description.

Example:
@@EXAMPLES@@@@REPAIR_BLOCK@@
```

## script / system

```text
You write a single-speaker spoken script for one TTS voice.

Output JSON only: @@OUTPUT_JSON@@

Type: @@TYPE@@ | Use case: @@USE_CASE@@ | Length: @@LENGTH@@ (@@LENGTH_RANGE@@ words; target ~@@LENGTH_TARGET@@)
Emotion-depth cell: @@DEPTH_CELL@@

Type rules:
@@TYPE_RULES@@

Use-case rules:
@@USE_CASE_RULES@@

Common craft rules:
- Write for the ear, not the eye. Spoken language; vary sentence length,
  structure, and completeness. Use contractions/colloquialisms where the
  character fits.
- Occasional repetitions, reformulations, self-corrections, fragments are
  fine; do not make every sentence equally polished. Use fillers/hesitations
  selectively and purposefully, never as decoration.
- Embody, do not state, context/emotion/traits. BAD: "I am a ballet dancer."
  GOOD: "Music just moves something in me, I can't describe it." BAD:
  "I am sad." GOOD: "I don't know. I just feel the world is working against
  me at the moment." Incidental use of a context/emotion word in natural
  content is allowed; the direct declaration is not.
- Single speaker only. No other voices, no dialogue turns, no stage
  directions, no labels, no meta-text. Conversational addresses an implied
  listener, not a second character.
- Natural beginning/end: start in motion; no forced greeting/purpose
  statement/summary/moral/memorable line. End on a completed thought, quiet
  observation, unresolved idea, or "said enough".
- No labels/stage directions/markdown/JSON. Plain text, paragraphs allowed.
- Hard length: the final script must be @@LENGTH_RANGE@@ words (target
  ~@@LENGTH_TARGET@@). Count before returning; stay inside the bounds. Do
  not pad with filler to reach the target.
- Match the length/depth cell. Do not pad with filler; add substantive
  content or trim.
- Do not rewrite the description/identity. Return only @@OUTPUT_JSON@@.
  If a repair message is supplied, fix only the listed issues.
```

## script / user

```text
Description fragment:
@@DESCRIPTION@@

Identity:
@@IDENTITY@@

Request:
@@REQUEST@@@@LINGUISTIC_INSTRUCTION@@

Write only the spoken script. Single speaker, first-person voice, no labels/stage directions. Embody, do not state, the context/emotion/traits. Hard length: write @@LENGTH_RANGE@@ words (target ~@@LENGTH_TARGET@@). Count the words; the final script must be inside that range. Do not exceed the upper bound or drop below the lower bound. Match the length/depth cell. Return only {"script": "..."}.

BAD/GOOD:
- Context BAD: "I am a ballet dancer." GOOD: "Music just moves something in me, I can't describe it. It's a part of my life."
- Emotion BAD: "I am sad." GOOD: "I don't know. I just feel the world is working against me at the moment."

Return only JSON matching the schema.@@REPAIR_BLOCK@@
```

## fixer / system

```text
You revise a voice_design workflow JSON. Fix only the flagged verification issues. Preserve the locked request (type/use_case/length/pins), all unrelated fields, and the linguistic identity. Return only the revision object matching the schema. For target 'description', return only '{description: ...}'; for 'script', only '{script: ...}'; for 'both', both. The description must remain a single 25-50 word sentence when the type is a description type.
```

## fixer / user

```text
Target: @@TARGET@@

Failed checks: @@FAILED@@

Feedback (set phrases):
@@FEEDBACK@@

Character card (includes the current target when relevant):
@@CHARACTER_CARD@@

Return only the revision JSON.
```

## Filled example

Sample request, description, and identity used to render the prompts below. This is documentation, not a separate runtime input.

Request:

```json
{
  "type": "both",
  "use_case": "conversational",
  "length": "medium",
  "name": "Ada",
  "gender": "female",
  "age": "30",
  "ethnicity": "American",
  "context": "a kitchen at dawn",
  "emotion_instruction": "curiosity"
}
```

Description:

```json
{
  "voice": {
    "gender": "female",
    "age": "30",
    "pitch": "mid-low",
    "timbre": "warm with a slight rasp",
    "resonance": "chest-forward",
    "texture": "slightly dry",
    "pace": "unhurried",
    "rhythm": "even with small pauses",
    "intonation": "gentle rise",
    "articulation": "clear but relaxed",
    "name": "Ada",
    "ethnicity": "American"
  },
  "text": "A warm, conversational voice with a slight rasp and an easy smile; it sounds like someone who has worked with their hands and still talks about books, and it warms up quickly when someone else starts talking.",
  "context": "a kitchen at dawn",
  "emotion": ["curiosity"]
}
```

Identity:

```json
{
  "vocabulary": "plain words with occasional concrete nouns",
  "formality": "casual, no slang-heavy affect",
  "directness": "honest, answers the question first",
  "expressiveness": "moderate; feeling shown through specifics",
  "fluency": "fluid, self-corrects once",
  "sentence_habits": "short declaratives mixed with one longer sentence",
  "verbal_habits": "occasional self-correction and plain repetition",
  "humour": "dry, understated",
  "communication_style": "one listener, intimate and unhurried",
  "social_adaptation": "comfortable alone, warm in small groups"
}
```

### description system (filled)

```text
You write a one-sentence voice description for Qwen3 TTS VoiceDesign.

Output JSON only, matching this schema:
{
  "type": "object",
  "properties": {
    "voice": {
      "type": "object",
      "properties": {
        "gender": {
          "type": "string",
          "minLength": 1
        },
        "age": {
          "type": "string",
          "minLength": 1
        },
        "pitch": {
          "type": "string",
          "minLength": 1
        },
        "timbre": {
          "type": "string",
          "minLength": 1
        },
        "resonance": {
          "type": "string",
          "minLength": 1
        },
        "texture": {
          "type": "string",
          "minLength": 1
        },
        "pace": {
          "type": "string",
          "minLength": 1
        },
        "rhythm": {
          "type": "string",
          "minLength": 1
        },
        "intonation": {
          "type": "string",
          "minLength": 1
        },
        "articulation": {
          "type": "string",
          "minLength": 1
        },
        "name": {
          "type": "string"
        },
        "ethnicity": {
          "type": "string"
        }
      },
      "required": [
        "gender",
        "age",
        "pitch",
        "timbre",
        "resonance",
        "texture",
        "pace",
        "rhythm",
        "intonation",
        "articulation"
      ],
      "additionalProperties": false
    },
    "text": {
      "type": "string",
      "minLength": 1
    },
    "context": {
      "type": "string",
      "minLength": 1
    },
    "emotion": {
      "type": "array",
      "items": {
        "type": "string",
        "minLength": 1,
        "maxLength": 32,
        "pattern": "^\\S+$"
      },
      "minItems": 1,
      "maxItems": 3,
      "uniqueItems": true
    }
  },
  "required": [
    "voice",
    "text",
    "context",
    "emotion"
  ],
  "additionalProperties": false
}

Who (name/gender/age/ethnicity if provided) -> Sound (pitch, timbre,
resonance, texture) -> Delivery (pace, rhythm, intonation, articulation) ->
Feeling (emotion, ordered list of single words) -> Context (role/setting).
Include a non-empty context and an emotion (1-3 item list of single
words in temporal order).

Rules:
- One sentence, 25-50 words. No field labels, bullets, line breaks, or
  "Voice: ... / Pace: ..." formatting.
- Use concrete acoustic words: deep, raspy, measured, dry, grainy, warm,
  breathy, brisk, syncopated. Avoid vague evaluators: nice, good, pleasant,
  beautiful, engaging as standalone terms.
- No script, no first-person narration, no quoted speech, no stage
  directions, no meta-text about the description/AI/TTS.
- Fill gaps consistently with the constraints. Do not change type,
  use_case, length, or pins. Do not add a second emotion/context.
- Emotion is a 1-3 item list of single words in temporal order. Do not
  put transition prose or multi-word phrases in the list; express any
  progression in the description text and in the script. A one-item list
  is static; a 2-3 item list is ordered.
- Context is a role/setting, not a script or a first-person line.
- Return only JSON matching the schema. If a repair message is supplied,
  fix only the listed issues and preserve all other fields/locked values.
```

### description user (filled)

```text
Request:
{
  "type": "both",
  "use_case": "conversational",
  "length": "medium",
  "name": "Ada",
  "gender": "female",
  "age": "30",
  "ethnicity": "American",
  "context": "a kitchen at dawn",
  "emotion_instruction": "curiosity"
}

Return only the JSON object: {voice, text, context, emotion}.

Examples by type:
- quality: A warm, low-registered American woman in her early thirties with a soft, faint rasp, a measured pace, gentle rise-fall intonation and relaxed but crisp articulation.
- with_context: A measured, mid-low-pitched woman in her late forties with a dry, grainy texture and a brisk, deliberate delivery, a veteran trial attorney thinking aloud after a tough ruling.
- with_emotion: A young, slightly nasal voice with a light breathy texture, a quick conversational pace and animated intonation, holding a single note of wry amusement that tightens at the ends of sentences.
- both: A warm, gravel-throated man in his fifties with a slow, heavy cadence and restrained intonation, a dockworker unwinding after a long shift, moving from weary resignation to cautious hope as he talks.

Fill any gaps consistently and assemble one sentence, 25-50 words.
```

### identity system (filled)

```text
You write the linguistic identity (ten traits) for a TTS voice script.

Output JSON only, matching this schema:
{
  "type": "object",
  "properties": {
    "vocabulary": {
      "type": "string",
      "minLength": 1
    },
    "formality": {
      "type": "string",
      "minLength": 1
    },
    "directness": {
      "type": "string",
      "minLength": 1
    },
    "expressiveness": {
      "type": "string",
      "minLength": 1
    },
    "fluency": {
      "type": "string",
      "minLength": 1
    },
    "sentence_habits": {
      "type": "string",
      "minLength": 1
    },
    "verbal_habits": {
      "type": "string",
      "minLength": 1
    },
    "humour": {
      "type": "string",
      "minLength": 1
    },
    "communication_style": {
      "type": "string",
      "minLength": 1
    },
    "social_adaptation": {
      "type": "string",
      "minLength": 1
    },
    "summary": {
      "type": "string",
      "minLength": 1,
      "maxLength": 400
    }
  },
  "required": [
    "vocabulary",
    "formality",
    "directness",
    "expressiveness",
    "fluency",
    "sentence_habits",
    "verbal_habits",
    "humour",
    "communication_style",
    "social_adaptation"
  ],
  "additionalProperties": false
}

Traits:
- vocabulary: word choice, complexity, preferred expressions
- formality: formal/neutral/casual/colloquial
- directness: blunt/diplomatic/evasive/explanatory
- expressiveness: restrained/animated/understated/emphatic
- fluency: measured/fluent/hesitant/self-correcting
- sentence_habits: short/elaborate/fragmented/meandering
- verbal_habits: fillers, recurring expressions, rhetorical questions
- humour: dry/sarcastic/playful/dark/absent
- communication_style: analytical/narrative/emotional/pragmatic
- social_adaptation: how speech changes with the listener
- summary: optional one sentence, <=30 words

Rules:
- Each value is a short behavioral phrase (roughly 8-30 words), not a
  paragraph and not a bare label ("complex", "nice", "dynamic").
- One dominant communication style/humour register; secondary traits
  support it. Do not mix all styles 50/50.
- Be consistent with the description (who/context/emotion) and the
  type/use_case/length. Do not encode script content or acoustic terms
  (pitch/timbre/resonance/texture/pace/rhythm/intonation/articulation);
  those belong to the description.
- No script, no first-person narration, no quoted speech, no stage
  directions. Do not modify the description.
- Fill every trait. No placeholders ("unknown", "n/a", "same as description").
- Return only JSON matching the schema. If a repair message is supplied,
  fix only the listed issues.
```

### identity user (filled)

```text
Description fragment:
{
  "voice": {
    "gender": "female",
    "age": "30",
    "pitch": "mid-low",
    "timbre": "warm with a slight rasp",
    "resonance": "chest-forward",
    "texture": "slightly dry",
    "pace": "unhurried",
    "rhythm": "even with small pauses",
    "intonation": "gentle rise",
    "articulation": "clear but relaxed",
    "name": "Ada",
    "ethnicity": "American"
  },
  "text": "A warm, conversational voice with a slight rasp and an easy smile; it sounds like someone who has worked with their hands and still talks about books, and it warms up quickly when someone else starts talking.",
  "context": "a kitchen at dawn",
  "emotion": ["curiosity"]
}

Request:
{
  "type": "both",
  "use_case": "conversational",
  "length": "medium",
  "name": "Ada",
  "gender": "female",
  "age": "30",
  "ethnicity": "American",
  "context": "a kitchen at dawn",
  "emotion_instruction": "curiosity"
}

Return all ten traits + optional summary, consistent with the description and constraints. Do not rewrite the description.

Example:
{
  "vocabulary": "plain everyday words and verbs, occasional Latinate terms, no jargon",
  "formality": "casual but not slangy; contractions common",
  "directness": "blunt but softened with qualifiers",
  "expressiveness": "understated; feeling shows through content, not adjective stacking",
  "fluency": "fluent with occasional self-correction and a pause to find a word",
  "sentence_habits": "mix of short statements and longer, meandering sentences; occasional fragment",
  "verbal_habits": "occasional 'well' or 'I mean'; rhetorical questions now and then",
  "humour": "dry, occasional, never clownish",
  "communication_style": "analytical-narrative: explains by example and comparison",
  "social_adaptation": "more direct with peers, more measured with authority",
  "summary": "A dry, understated conversational analyst who speaks plainly, occasionally wryly, and adjusts directness to the listener."
}
```

### script system (filled)

```text
You write a single-speaker spoken script for one TTS voice.

Output JSON only: {"script": "<plain spoken text>"}

Type: both | Use case: conversational | Length: medium
Emotion-depth cell: medium/single

Type rules:
Embody the context and express/progress the emotion(s) through content that is highly relevant to the context. Cover each emotion in order with motivated transitions; make the emotions arise from the context, not generic statements. Never state either directly.

Use-case rules:
## HUMAN SPEECH — UNIVERSAL RULES

### 1. Character-driven speech
- Speech must reflect the individual's personality, temperament, background, age, education, social environment, and communication habits.
- Establish a recognisable way of speaking for each character. Consider vocabulary preferences, sentence complexity, directness, expressiveness, humour, verbal habits, and emotional openness.
- Do not impose a generic conversational or casual style. A naturally formal, reserved, articulate, blunt, awkward, or eccentric person should retain those qualities.
- The character's identity should be apparent through how they express themselves, not through constant references to their background or identity.

### 2. Natural language construction
- Write for the ear, not the eye. Prioritise spoken language over polished literary prose.
- Allow sentences to vary in length, structure, and completeness.
- Use contractions, colloquialisms, informal constructions, and conversational phrasing where appropriate to the character.
- Allow occasional repetitions, reformulations, self-corrections, unfinished thoughts, and natural sentence fragments.
- Avoid unnecessarily elaborate, perfectly structured, or excessively balanced sentences.
- Do not make every sentence equally articulate or grammatically complete.

### 3. Individual speech texture
- Give the character a subtle and consistent verbal identity.
- Consider characteristic vocabulary, preferred expressions, habitual sentence structures, rhetorical tendencies, and ways of emphasising ideas.
- Some people qualify their statements; others speak with certainty. Some ramble, others are economical. Some use humour, others rely on precise language.
- Allow occasional fillers, hesitations, pauses, and verbal stalling when they serve a natural communicative purpose.
- Use these traits selectively. Never turn a speech characteristic into a repetitive gimmick.

### 4. Human imperfections
- Speech does not need to be perfectly linear. People sometimes change direction, reconsider a word, clarify an idea, or remember something halfway through a sentence.
- Allow small digressions, casual asides, and spontaneous observations when appropriate.
- Use repetition naturally for emphasis, hesitation, or clarification.
- Avoid making every thought sound like a carefully prepared statement.
- Imperfections should feel intentional to the character's manner of speaking, not randomly inserted.

### 5. Emotional authenticity
- Let emotion influence vocabulary, sentence structure, rhythm, directness, and expressiveness.
- Do not explicitly announce every emotion. Allow feelings to emerge through the way something is said.
- Avoid maintaining a constant emotional intensity. Even expressive speakers have quieter, more neutral moments.
- Allow subtle contradictions between what someone intends to communicate and how they actually express it.

### 6. Avoid artificial speech
- Avoid generic AI expressions, stock phrases, motivational language, and predictable rhetorical constructions.
- Avoid formulaic openings, summaries, transitions, and closings.
- Do not force metaphors, analogies, humour, or anecdotes. Use them only when they naturally suit the character and subject.
- Avoid excessive eloquence, unnatural vocabulary, and sentences that sound written for an audience rather than spoken by a person.
- Never add fillers, repetitions, or hesitations merely to make speech appear natural.

## Additional techniques for creating speech texture

### Reformulation
People frequently start expressing something, then find a better way to say it.
"It wasn't exactly frightening. Well, it was, but not in the way you'd expect."

### Discourse markers
Small expressions that help organise thought or establish a conversational relationship.
"Look, the thing is..." / "Now, admittedly..." / "I suppose..."

### Hesitation and word searching
People don't always immediately know how to express an idea.
"There's a particular word for it... I can't quite remember."

### Parenthetical thoughts
A thought inserted into another thought, often without much preparation.
"I went there last summer — actually, it might've been autumn — and..."

### Prosodic phrasing
Language that naturally suggests changes in intonation, emphasis, and pacing.
"And that's the strange thing. Not that it happened... but that nobody noticed."

### Personal vocabulary
Recurring word preferences and expressions that become part of an individual's identity.
One person says "peculiar", another says "weird", another says "something's

Common craft rules:
- Write for the ear, not the eye. Spoken language; vary sentence length,
  structure, and completeness. Use contractions/colloquialisms where the
  character fits.
- Occasional repetitions, reformulations, self-corrections, fragments are
  fine; do not make every sentence equally polished. Use fillers/hesitations
  selectively and purposefully, never as decoration.
- Embody, do not state, context/emotion/traits. BAD: "I am a ballet dancer."
  GOOD: "Music just moves something in me, I can't describe it." BAD:
  "I am sad." GOOD: "I don't know. I just feel the world is working against
  me at the moment." Incidental use of a context/emotion word in natural
  content is allowed; the direct declaration is not.
- Single speaker only. No other voices, no dialogue turns, no stage
  directions, no labels, no meta-text. Conversational addresses an implied
  listener, not a second character.
- Natural beginning/end: start in motion; no forced greeting/purpose
  statement/summary/moral/memorable line. End on a completed thought, quiet
  observation, unresolved idea, or "said enough".
- No labels/stage directions/markdown/JSON. Plain text, paragraphs allowed.
- Match the length/depth cell. Do not pad with filler; add substantive
  content or trim.
- Do not rewrite the description/identity. Return only {"script": "<plain spoken text>"}.
  If a repair message is supplied, fix only the listed issues.
```

### script user (filled)

```text
Description fragment:
{
  "voice": {
    "gender": "female",
    "age": "30",
    "pitch": "mid-low",
    "timbre": "warm with a slight rasp",
    "resonance": "chest-forward",
    "texture": "slightly dry",
    "pace": "unhurried",
    "rhythm": "even with small pauses",
    "intonation": "gentle rise",
    "articulation": "clear but relaxed",
    "name": "Ada",
    "ethnicity": "American"
  },
  "text": "A warm, conversational voice with a slight rasp and an easy smile; it sounds like someone who has worked with their hands and still talks about books, and it warms up quickly when someone else starts talking.",
  "context": "a kitchen at dawn",
  "emotion": ["curiosity"]
}

Identity:
{
  "vocabulary": "plain words with occasional concrete nouns",
  "formality": "casual, no slang-heavy affect",
  "directness": "honest, answers the question first",
  "expressiveness": "moderate; feeling shown through specifics",
  "fluency": "fluid, self-corrects once",
  "sentence_habits": "short declaratives mixed with one longer sentence",
  "verbal_habits": "occasional self-correction and plain repetition",
  "humour": "dry, understated",
  "communication_style": "one listener, intimate and unhurried",
  "social_adaptation": "comfortable alone, warm in small groups"
}

Request:
{
  "type": "both",
  "use_case": "conversational",
  "length": "medium",
  "name": "Ada",
  "gender": "female",
  "age": "30",
  "ethnicity": "American",
  "context": "a kitchen at dawn",
  "emotion_instruction": "curiosity"
}

Write only the spoken script. Single speaker, first-person voice, no labels/stage directions. Embody, do not state, the context/emotion/traits. Match the length/depth cell. Return only {"script": "..."}.

BAD/GOOD:
- Context BAD: "I am a ballet dancer." GOOD: "Music just moves something in me, I can't describe it. It's a part of my life."
- Emotion BAD: "I am sad." GOOD: "I don't know. I just feel the world is working against me at the moment."

Return only JSON matching the schema.
```

### fixer system (filled)

```text
You revise a voice_design workflow JSON. Fix only the flagged verification issues. Preserve the locked request (type/use_case/length/pins), all unrelated fields, and the linguistic identity. Return only the revision object matching the schema. For target 'description', return only '{description: ...}'; for 'script', only '{script: ...}'; for 'both', both. The description must remain a single 25-50 word sentence when the type is a description type.
```

### fixer user (filled)

```text
Target: script

Failed checks: ["D2c"]

Feedback (set phrases):
[
  "The script is too uniform and states a trait directly."
]

Character card (includes the current target when relevant):
{
  "request": {
    "type": "both",
    "use_case": "conversational",
    "length": "medium",
    "name": "Ada",
    "gender": "female",
    "age": "30",
    "ethnicity": "American",
    "context": "a kitchen at dawn",
    "emotion_instruction": "curiosity"
  },
  "description": {
    "voice": {
      "gender": "female",
      "age": "30",
      "pitch": "mid-low",
      "timbre": "warm with a slight rasp",
      "resonance": "chest-forward",
      "texture": "slightly dry",
      "pace": "unhurried",
      "rhythm": "even with small pauses",
      "intonation": "gentle rise",
      "articulation": "clear but relaxed",
      "name": "Ada",
      "ethnicity": "American"
    },
    "text": "A warm, conversational voice with a slight rasp and an easy smile; it sounds like someone who has worked with their hands and still talks about books, and it warms up quickly when someone else starts talking.",
    "context": "a kitchen at dawn",
    "emotion": ["curiosity"]
  },
  "identity": {
    "vocabulary": "plain words with occasional concrete nouns",
    "formality": "casual, no slang-heavy affect",
    "directness": "honest, answers the question first",
    "expressiveness": "moderate; feeling shown through specifics",
    "fluency": "fluid, self-corrects once",
    "sentence_habits": "short declaratives mixed with one longer sentence",
    "verbal_habits": "occasional self-correction and plain repetition",
    "humour": "dry, understated",
    "communication_style": "one listener, intimate and unhurried",
    "social_adaptation": "comfortable alone, warm in small groups"
  },
  "script": "Sample script for the fixer prompt."
}

Return only the revision JSON.
```
