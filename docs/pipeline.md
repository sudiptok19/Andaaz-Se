# Processing pipeline (Phases 3–6)

```
browser ──POST /complete──▶ ApiFunction ──(verified upload, QUEUED)──┬─▶ PipelineFunction {"action":"start"}
                                                                      └─▶ PipelineFunction {"action":"analyse_video"}

speech branch                                         video branch (runs in parallel)
  start Amazon Transcribe  → TRANSCRIBING               Bedrock Converse, Nova 2 Lite reads the video from S3
  EventBridge "Transcribe Job State Change"             forced tool call → schema validation
  normalise → jobs/{id}/transcript.json                 → jobs/{id}/visual.json
  → ANALYSING_VIDEO, then join                          videoStatus = DONE | FAILED, then join

join: when status = ANALYSING_VIDEO and videoStatus is finished → GENERATING_RECIPE,
      then the pipeline invokes itself with {"action":"reconcile"} (a fresh 300 s budget)

reconcile (Phase 5):
  Strands agent (Nova 2 Lite) quotes ingredient + quantity words per transcript line
  → every quote checked against the transcript; one correction round if many fail
  → names normalised by the lexicon, quantity phrases classified (no conversion)
  → align_events: speech + video merged, duplicates removed, conflicts flagged
  → jobs/{id}/reconciled.json

estimate (Phase 6, same invocation, no model):
  family-note calibration + quantity rules + verified density ranges
  → honesty schema → jobs/{id}/estimates.json → NEEDS_REVIEW until Phase 7 (PIPELINE_LAST_STAGE=ESTIMATE)
```

## Rules the code enforces

- **Video never measures.** Nova is asked for observations only. Any quantity cue that looks like a measurement
  (`200 g`, `2 cups`, `1 tbsp`, `30ml`…) is dropped and the drop is recorded in that observation's `limitations`.
- **Invalid model output is dropped, not repaired.** Unknown actions, negative or non-numeric times, empty
  descriptions and moments after the end of the video are discarded and counted (`droppedCount`).
- **Video failure is not job failure.** Bedrock refusal, timeout or unusable output sets `videoStatus = FAILED`
  and the job continues **speech-only** (`speechOnly: true`, shown in the UI). A speech failure still fails the job.
- **Exactly once.** Status changes are conditional writes. Duplicate events, Lambda retries and either branch
  finishing first all end in one transition.
- **Bounded time.** Bedrock read timeout 120 s × 2 attempts < 300 s Lambda timeout, so a hung call is caught and
  recorded instead of leaving the job waiting.

## Reconciliation (Phase 5)

The model does one narrow job: point at the words. Code does the rest.

- **Quotes are verified.** Every `ingredientWords` / `quantityWords` the agent returns must appear in the cited
  transcript line (case, spacing and punctuation aside). A wrong line reference is corrected only when the exact
  words are on the line next to it. Quantities that aren't in the transcript are dropped; the ingredient is kept.
- **Lexicon first.** `app/reasoning/lexicon.py` maps ~70 ingredients across English, romanised Indian languages and
  native scripts (chawal / চাল / rice). When it knows the cook's word, it overrides the model's name.
- **Quantity phrases are classified, never converted:** standard_measure (aadha kilo, dhai sau gram), utensil_measure
  (do katori, ek chammach), handful (mutthi), pinch (chutki), count (do pyaaz), qualitative (thoda sa, swaad anusaar,
  andaaz se), unknown.
- **Alignment rules** (`app/reasoning/align.py`):
  - consecutive frames of one action on one ingredient (gap ≤ 3 s) are one visual event;
  - a mention matches a visual addition of the same ingredient from 15 s before to 20 s after it is spoken;
  - several mentions of one visual addition are one event (no double counting);
  - a mention whose only nearby (≤ 8 s), clearly visible, unexplained addition shows a different known ingredient
    is **conflicted**: both are kept and nothing is chosen;
  - an unsupported repeat within 30 s merges only if it adds no new amount; otherwise it is kept and flagged;
  - visual additions nobody mentioned are kept as **visually inferred**; stirring etc. are kept as actions.
- **Bounded:** at most 6 agent turns, 2 structured-output attempts and 60k tokens per attempt; 60 s Bedrock read
  timeout.

### Packaging

Strands ships as a Lambda layer built for Linux arm64 by `scripts/build-layer.ps1` (uv cross-platform resolve,
~64 MB). Only the pipeline function uses it.

## Quantity estimation (Phase 6)

Deterministic, in `app/estimation/`. What produces a number:

| The cook said | Result |
|---|---|
| a weight or volume ("aadha kilo", "200 ml") | stated, high confidence, converted only kg→g / l→ml |
| a count ("do pyaaz") | stated count ("2 onions"), high |
| tsp / tbsp | stated in tsp / tbsp, medium (may be an everyday spoon) |
| "measuring cup" | estimated range, medium (US 236.6 ml vs metric 250 ml unknown) |
| katori, glass, cup, spoon, handful, pinch **with** a family note ("the katori holds 150 ml") | estimated, medium (low if the note says "about" or uses cups) |
| the same **without** a family note | not estimated: the phrase is kept, and the user is asked how much it holds |
| "thoda sa", "to taste", "andaaz se", nothing | not estimated |
| seen on video only | not estimated (a camera can't weigh food) |
| speech and video disagree | conflicted, never estimated, review required |

- **Family calibration** is read from the job's "Anything we should know?" note (`calibration.py`). A weight
  calibration ("a mutthi of rice is 100 g") applies only to that ingredient.
- **Grams only with a verified density** (`reference.py`): all-purpose flour, gram flour, butter, cashews
  (King Arthur Baking chart, rows checked verbatim; US cup assumed, ±15%) and water, milk, oil (physical
  density). Everything else is estimated in ml and says why. More rows from that chart came back only as a
  summary of a truncated page and were deliberately left out.
- **No false precision:** ranges are rounded outward (1 / 5 / 10 / 50 steps by size).
- **Video cross-check:** if the cook said "do mutthi" but the video clearly shows three scoops, confidence drops a
  level and the item is marked for review.
- **Honesty schema** (`schema.py`, pydantic): rejects any result that breaks playbook §5.5, e.g. an estimated
  handful without calibration, a high-confidence estimate, an amount on a video-only or not-estimated item, or an
  estimate with no stated assumptions.

## Model and formats

- Model: `us.amazon.nova-2-lite-v1:0` (template parameter `VideoModelId`). In us-east-1 Nova 2 Lite is offered
  through the `us.` cross-region inference profile.
- Nova reads MP4, MOV and WebM from S3 (≤ 1 GB) and samples about 1 frame per second. It does not hear audio, so its
  observations are independent of what the cook said.
- Amazon Transcribe does **not** accept MOV; such uploads fail at the speech step with a message asking for MP4.

## Known gaps (Phase 8 hardening)

- EventBridge delivery is best-effort; there is no sweeper yet for a job whose completion event never arrives.
- If the pipeline Lambda crashes hard (not a timeout) mid-video-call, a retry within 300 s is refused and the job
  waits at ANALYSING_VIDEO. A sweeper would mark such jobs speech-only.

## Account status (2026-12-17)

Phase 5 smoke test on Lambda (synthetic job, deleted afterwards): Strands loaded from the layer and the call
reached Bedrock, which refused with the account-level `Operation not allowed`; the job failed safely at
GENERATING_RECIPE.

Deployed and wired, but the AWS account cannot yet call the AI services:

- Amazon Transcribe: `SubscriptionRequiredException`.
- Amazon Bedrock: `Operation not allowed`; `get-foundation-model-availability` reports
  `authorizationStatus: NOT_AUTHORIZED` for Amazon Nova.

Until AWS unblocks the account, live jobs fail at the Listening step with a safe message.

## Demo mode (no AWS)

`frontend/.env.demo.local` containing `VITE_API_BASE_URL=` (empty), then:

```
npm --prefix frontend run dev -- --mode demo --port 5174
```

The app runs on sample data, including the "What we heard" and "What we saw" panels.

## Checks run (Phase 6)

- `pytest`: 155 passed (37 new, covering every case in playbook §13's test table that applies to estimation).
  `ruff check` / `ruff format --check`: clean. `sam validate --lint`, `sam build`, `sam deploy`: succeeded.
- Not run live: the estimator runs after the Strands step, which the account block stops at Bedrock.

## Checks run (Phase 5)

- `pytest`: 118 passed (59 new). The Strands tests run the real Strands agent with a stubbed Bedrock client, so
  each request is validated against the Bedrock API model.
- `ruff check` and `ruff format --check`: clean. `sam validate --lint`, `sam build`, `sam deploy`: succeeded.

## Checks run (Phase 4)

- `pytest`: 59 passed (24 new for Phase 4, including a botocore Stubber check that the Converse request matches the
  real Bedrock API shape). `ruff check`: clean. Frontend `tsc -b` and `oxlint`: clean.
- `sam validate --lint`, `sam build`, `sam deploy`: succeeded.
- Live upload on AWS: both branches were invoked; speech was refused by the account block, and the video branch
  correctly stood down because the job had already failed.
- Demo mode at 375 px: "What we saw" renders, no horizontal overflow.
