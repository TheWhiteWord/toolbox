# Script — one speaker, written for the ear

The script is the spoken text the TTS reads: one speaker, first-person by
default for generated scripts, shaped by the type, use case, length, and
emotion-depth cell. It embodies the description and identity; it does not
re-derive them. For `reading`, use the bundled text instead of generating.

## Inputs

- description fragment (voice/text/context/emotion) and identity object;
- type, use_case, length; optional `linguistic_instruction`/revision
  issues; optional reading text for `reading`.
- Do not modify the description or identity. If a conflict appears, fix or
  clarify rather than forcing an inconsistent script.

## Length and emotion-depth targets

Target rate: ~150 words/minute (≈2.5 words/second), English. These are
guidelines, not strict limits.

| Length | Target duration | Target words | Acceptable range | Notes |
|---|---|---|---|---|
| `short` | ~15 s | ~38 | 30–50 | One beat; a small arc if one emotion; tight if multiple. |
| `medium` | ~90 s | ~225 | 190–270 | A full short piece; good emotional range or meaningful beats for each emotion. |
| `long` | ~180 s | ~450 | 390–540 | Extended piece; extensive range/depth per emotion with transitions. |

The script step computes/uses the word count and an estimated duration;
the auto-check uses the word range, not a strict duration. If outside the
range, it retries generation with a length-specific prompt (initial plus up
to 3 retries). If still out of range, the error states the target max/min,
the provided count, and whether to shorten or lengthen — e.g.
`50 words max required, provided 204. The script needs to be shorter.`
Expand/compress with substantive content or trim — do not pad with filler
to hit a number. English-only; other languages have different
words/second.

| Length | Single emotion | Multiple emotions (2–3) |
|---|---|---|
| `short` | **Some range** for that emotion: a small arc within the feeling — a shift in intensity/phrasing, not a full progression. ~30–50 words. | **Minimal range/depth for each**: each emotion gets a brief beat; transitions clear but economical. ~30–50 words total. |
| `medium` | **Good range**: a clear emotional through-line with subtle variances. ~190–270 words. | **Some range/depth for each + good transitions**: each emotion gets a meaningful beat; smooth, motivated shifts. ~190–270 words. |
| `long` | **Extensive range**: full opportunity, subtle variances, peaks/lulls, more and less intense moments. ~390–540 words. | **Good range/depth for each + good transitions**: each emotion gets depth; transitions are motivated and smooth. ~390–540 words. |

For a single emotion, do not invent a progression; explore the range of
that one feeling (more/less intense, different facets) rather than jumping
to a new emotion. For multiple emotions, cover each in the stated order;
include transitional states/phrases that bridge them naturally. Do not
make shifts abrupt or merely label the new emotion. The depth is about
content opportunity, not emotion labels; the voice-generation instruction
supplies the emotion context.

## Type-specific content rules

- `quality`: no mandated context or emotion. Write a coherent single-speaker
  script for the use case and length, consistent with the voice/identity.
  Any emotional arc should be incidental to the character/use case, not a
  required labeled progression. The script still sounds like the person
  and fits the length.
- `with_context`: embody the context without stating it. Use the full
  character traits and provide natural quality variation (sound and
  delivery) through content, punctuation, and rhythm — not labels.
  BAD: "I am a ballet dancer." GOOD: "Music just moves something in me,
  I can't describe it. It's a part of my life." The context should be
  inferable from details, imagery, action, sensory cues, or references —
  not named or explained. The character can mention activities/objects/
  settings that imply the role, but the script should not stop to explain
  who they are.
- `with_emotion`: provide content that expresses the emotion(s) and/or the
  progression, coherent with the character traits (age/sex importantly).
  The voice-generation instruction provides the emotion context; the
  script provides content that can express it. Never state the emotion
  directly. BAD: "I am sad." GOOD: "I don't know. I just feel the world
  is working against me at the moment." Give the TTS material to express
  the feeling: imagery, avoidance, emphasis, rhythm, what is said and what
  is underplayed. For multiple emotions, allocate beats per the matrix and
  include transitions. For a single emotion, explore its range rather than
  announcing it.
- `both`: both rules apply. Use the context to create content that portrays
  the emotions and their transitions, at the depth allowed by the number
  of emotions vs length, and make those emotions highly relevant to the
  context. The context motivates the emotional shifts; the script embodies
  both without exposing either. Example shape: a dockworker unwinding after
  a long shift, moving from weary resignation to cautious hope — the
  content should feel like that situation and that movement, not "I am a
  dockworker, and I am tired, then hopeful."

## Use-case rules

- `conversational` → `docs/human_speech_rules.md` + `docs/tecnhiques.md`.
  Operative constraints:
  - Character-driven speech: personality, temperament, background, age,
    education, social environment, communication habits; no generic casual
    style imposed on a formal/reserved/blunt/awkward character.
  - Write for the ear, not the eye; spoken language; vary sentence length,
    structure, completeness; contractions/colloquialisms where appropriate;
    occasional repetitions, reformulations, self-corrections, fragments;
    avoid unnecessarily elaborate/perfectly balanced sentences.
  - A subtle, consistent verbal identity; characteristic vocabulary,
    expressions, sentence structures, rhetorical tendencies; use
    fillers/hesitations selectively, never as a gimmick.
  - Human imperfections: direction changes, reconsideration, clarification,
    small digressions, natural repetition; intentional to the character,
    not random.
  - Emotional authenticity: emotion influences vocabulary/structure/rhythm/
    directness/expressiveness; do not announce every emotion; avoid
    constant intensity; allow subtle contradictions.
  - Avoid artificial speech: generic AI expressions, stock phrases,
    motivational language, predictable rhetorical constructions, formulaic
    openings/summaries/transitions/closings, forced metaphors/anecdotes/
    humour, excessive eloquence, written-for-an-audience sentences. Never
    add fillers/repetitions/hesitations merely to seem natural.
- `monologue` → `docs/monologue_rules.md` + `docs/tecnhiques.md`. Operative
  constraints:
  - Thought progression: develop/express thoughts in real time; ideas
    emerge, connect, occasionally change direction; not every sentence
    advances the central point; arrive at ideas gradually; vary how thoughts
    are introduced.
  - Organic flow: vary sentence length/complexity; longer flowing thoughts
    with short statements/fragments/emphatic remarks; sentences can develop
    unexpectedly; natural transitions, not formal linking phrases; permit
    restatements/elaborations/emphasis changes; no neat conclusion every
    time.
  - Conversational spontaneity: casual asides, observations, rhetorical
    questions, digressions; analogies/anecdotes/examples when natural;
    address an implied listener occasionally; natural fillers/hesitations
    ("well", "I mean", "you know", "actually", "let's see"); allow
    stalling/searching/reconsidering/clarifying occasionally.
  - Verbal personality: a recognisable individual voice; characteristic
    vocabulary, expressions, sentence habits, humour, formality,
    conversational tendencies; consider how the character approaches
    explanation (methodical, emotional, analytical, indirect, enthusiastic,
    reluctant); some elaborate, some get to the point; some think aloud,
    some formulate carefully; avoid artificially witty/philosophical/
    eloquent/informal unless the personality supports it.
  - Dynamic delivery and rhythm: pace/energy rise and fall with the subject
    and emotional progression; alternate flowing passages, deliberate
    statements, brief pauses, emphasis; important ideas get more space;
    avoid constant cadence/intensity/expressiveness; punctuation suggests
    phrasing, breathing, hesitation, emphasis without overloading.
  - Emotional/psychological progression: emotion influences the monologue;
    the speaker may become more animated/reflective/uncertain/frustrated/
    amused/subdued; changes emerge organically, not abrupt/predetermined;
    avoid every sentence explicitly communicating the emotion; let emotion
    sometimes remain beneath the surface.
  - Natural beginning and ending: no default greetings/introductions/
    declarations of purpose/artificial openings; begin mid-thought/with an
    observation/an event/directly; no forced concluding statement/summary/
    lesson/memorable final line; end naturally (completed thought, quiet
    observation, unresolved idea, or "said enough").
  - Avoid over-polishing: not an essay disguised as speech; avoid perfectly
    symmetrical arguments, overly structured explanations, repetitive
    paragraph patterns; not every digression meaningful/insightful; avoid
    excessive rhetorical questions/manufactured anecdotes/conspicuous
    spontaneity; it should feel like a person expressing themselves, not a
    writer demonstrating naturalness.
- `reading` → no generation. Use the bundled
  `toolbox/audio/data/reading/hills_ebro.txt` (216 words, 8 paragraphs,
  narration with dialogue). It is read by one TTS voice as a passage; it is
  not subject to the generated-script single-speaker/label rules in the
  same way. If the file is unavailable, ask the user for the passage; do
  not invent one. `length` is echoed but not used to select/generate text;
  verification reports the 216-word count and a length mismatch as
  informational, not a failure.

Shared techniques from `docs/tecnhiques.md` are tools, not requirements:
reformulation, discourse markers, hesitation/word searching, parenthetical
thoughts, prosodic phrasing, and personal vocabulary. Use them when the
character/content fit; never as decoration or a checklist.

## Common writing craft rules

- Write for the ear, not the eye. Spoken language over polished literary
  prose. Vary sentence length, structure, and completeness. Use
  contractions, colloquialisms, and conversational phrasing where the
  character fits.
- Allow occasional repetitions, reformulations, self-corrections,
  unfinished thoughts, and fragments. Do not make every sentence equally
  articulate or grammatically complete.
- Give the character a consistent verbal identity drawn from the identity
  object: vocabulary, formality, directness, expressiveness, fluency,
  sentence habits, verbal habits, humour, communication style, social
  adaptation. Embody them; do not mention them.
- Let emotion influence vocabulary, structure, rhythm, directness, and
  expressiveness. Do not explicitly announce every emotion; allow subtle
  contradictions and quieter moments.
- Avoid generic AI expressions, stock phrases, motivational language,
  predictable rhetorical constructions, formulaic openings/summaries/
  transitions/closings, forced metaphors/anecdotes/humour, excessive
  eloquence, and sentences written for an audience rather than a person.
- Never add fillers/repetitions/hesitations merely to seem natural. Use
  them selectively and purposefully.
- Single speaker. No other voices, no dialogue turns, no stage directions,
  no labels, no meta-text. Conversational = addressing an implied listener.
- Natural beginning and ending: start where the thought/character naturally
  starts (mid-thought, observation, event, direct approach); do not force a
  greeting, purpose statement, summary, lesson, or memorable final line.
  End naturally (completed thought, quiet observation, unresolved idea, or
  "said enough").
- Self-contained: the TTS reads only the script; it must make sense alone.
- Punctuation: natural punctuation; ellipses/dashes/commas can suggest
  pauses/hesitation/emphasis where the character fits; do not overload or
  use all caps. The TTS may interpret punctuation as prosody.
- Plain text: no markdown, bullets, JSON, or labels. Paragraphs are fine.
- Content policy: this step does not add a separate safety filter; the
  caller is responsible for the script content.

## BAD/GOOD

- Context BAD: "I am a ballet dancer." GOOD: "Music just moves something
  in me, I can't describe it. It's a part of my life."
- Emotion BAD: "I am sad." GOOD: "I don't know. I just feel the world is
  working against me at the moment."
- Labels/stage directions BAD: "[sighs] I can't do this anymore."
  GOOD: "I can't do this anymore."
- Second speaker/dialogue BAD: "— You're late. — I know." GOOD: single
  speaker addressing an implied listener: "I know I'm late. The bus
  didn't come."

## Composition template (guiding beats, not a formula)

1. Start in motion (no greeting/purpose statement).
2. Context beat(s) if `with_context`/`both`: sensory/action/detail that
   implies the context, without naming it.
3. Emotion beat(s) if `with_emotion`/`both`: one beat per emotion in
   order, with content that expresses it; transitions between multiple
   emotions; for a single emotion, a small arc/range rather than a new
   emotion.
4. Development: voice/identity traits through word choice, sentence
   habits, humour, directness, social adaptation.
5. Close naturally: completed thought, quiet observation, unresolved idea,
   or "said enough"; no forced summary/moral/memorable line.

Mark it as a guide: the rules forbid formulaic openings/closings and
over-structuring, so the beats may be compressed, reordered, or merged when
the character/content calls for it.

## Output

Plain text only: the script, paragraphs allowed, no JSON/markdown/labels.
Do not include a `script` key in the spoken output; if you are building a
workflow object, the `script` field carries this text and must match
`../schema/script.schema.json` (`{"script": "..."}` — the envelope, not the
spoken text). Keep the description/identity unchanged.

## Shared checklist

1. Non-empty plain text — script only; no JSON/markdown/labels.
2. Single speaker — one voice; conversational addresses an implied
   listener, not a second speaker.
3. Length — word count within the length range; estimate informational; no
   padding/trimming that harms the piece.
4. Depth cell — the script matches the length × single/multiple emotion
   cell; single explores range within one emotion; multiple covers each in
   order with transitions.
5. No labels/stage directions — no `[...]`, `(...)`, meta-instructions,
   emotion/context labels, or descriptions of delivery.
6. Embody, don't state — no "I am a <context>", "I am <emotion>", or
   equivalent direct statements; BAD/GOOD compliance. Incidental use of a
   context/emotion word in natural content is allowed.
7. Type rules — quality no mandated context/emotion; with_context embodies;
   with_emotion expresses/progresses; both both.
8. Use-case rules — conversational/monologue follow the relevant rules
   file + techniques; reading is bundled text (no generation).
9. Craft/naturalness — spoken not written; varied sentence length/structure;
   purposeful imperfections only; no over-polishing, generic AI expressions,
   stock phrases, formulaic openings/closings, forced metaphors or
   anecdotes; natural beginning/end, no forced summary/moral.
10. Consistency — matches the description (voice/context/emotion) and the
    identity (ten traits); age/sex; no contradictions; description/identity
    unchanged.
11. Self-contained — the TTS can read the script alone and make sense.

Report the script (plain text), word count/estimate, the length/depth cell,
and any assumptions/conflicts; wait for the go-ahead to verification. For
`reading`, say the bundled passage is being used and that generation was
skipped.

## Revision contract

A revision targets `script` (or `both`), carries the character card
(request/description/identity, plus the current target when relevant), and
the failed-check issues.

- **Script-only:** fix the flagged script issues; preserve the description,
  identity, locked request, and unrelated script content; re-run the
  self-check; return the full script.
- **Both:** re-run description and script with the issues; the identity
  stays unless the issues touch it.
- Minimal edits: fix the flagged issue, not the whole creative direction.
  Change one section/beat/emotion/dimension at a time where possible.
- If a conflict with the description/identity appears, fix/clarify rather
  than forcing an inconsistent script.