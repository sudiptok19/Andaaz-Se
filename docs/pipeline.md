# Processing pipeline (Phases 3–8)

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
  → honesty schema → jobs/{id}/estimates.json, then self-invoke {"action":"write_recipe"}

write_recipe (Phase 7):
  Strands writer drafts steps citing evidence ids → validated (times from citations, no amounts in steps)
  → fallback: steps from the timeline if the writer fails twice
  → RECIPE#rcp_… saved (idempotent) → job COMPLETED, or NEEDS_REVIEW with the recipe attached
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

## Recipe writing (Phase 7)

- **The writer only words things.** Each step must cite transcript lines, ingredients or video actions that exist.
  Step times are computed from those citations, never taken from the model. Steps that state amounts ("200 g",
  "two handfuls", "a pinch") are rejected: amounts belong in the ingredient list. Quotes must be verbatim. One
  correction round, then **fallback steps** drafted from the timeline, and the recipe is marked for review.
- **Title, cook and servings come from the family**, never the model, except a suggested title when none was given.
  Servings are read only from the family note ("Serves four").
- **Saved once.** Recipe ids derive from job ids (`rcp_<same hex>`) and the write is conditional, so retries never
  duplicate a recipe.
- **COMPLETED vs NEEDS_REVIEW:** a recipe is flagged when speech and video disagree, an amount needs checking, the
  steps came from the fallback, or steps were dropped. The reasons are stored and shown.
- **Demo data matches the real estimator** (`frontend/src/mocks/recipes.ts`): no grams from a handful, a pour or
  an unknown spoon; household utensils only via a family note.

## Model and formats

- Model: `us.amazon.nova-2-lite-v1:0` (template parameter `VideoModelId`). In us-east-1 Nova 2 Lite is offered
  through the `us.` cross-region inference profile.
- Nova reads MP4, MOV and WebM from S3 (≤ 1 GB) and samples about 1 frame per second. It does not hear audio, so its
  observations are independent of what the cook said.
- Amazon Transcribe does **not** accept MOV; such uploads fail at the speech step with a message asking for MP4.

## Hardening (Phase 8)

**Sweeper.** An EventBridge schedule invokes the pipeline Lambda with `{"action": "sweep"}` every 5 minutes.
Jobs in progress carry `GSI2PK = "ACTIVE"`, `GSI2SK = <when the stage began>`; terminal statuses remove the
keys, so the sparse `GSI2` index (keys only) holds just live work. Every step is idempotent, so the sweeper
re-sends lost work:

| Stuck in | Cause | Sweeper does |
|---|---|---|
| QUEUED > 5 min | the API's invoke was lost | re-send `start` + `analyse_video` |
| TRANSCRIBING > 3 min | Transcribe's EventBridge event was lost | read the Transcribe job; replay a finished result; fail after 75 min |
| ANALYSING_VIDEO | both halves done, join missed | join again |
| ANALYSING_VIDEO | video call dead (claim > 330 s) or never started (10 min) | mark video failed → speech-only |
| GENERATING_RECIPE | reconcile or write_recipe lost or timed out | re-send that step |

A step is re-sent at most twice (`sweepNudges`), then the job fails with `PIPELINE_TIMEOUT` and a plain
message. One job's error never stops the sweep. While DynamoDB is still building the index (first deploy)
the sweep skips. `{"action": "backfill_active_index"}` indexes jobs created before Phase 8 (run once).

**Cleanup.**

- Deleting a recipe removes the video, everything under `uploads/`, `jobs/` and `work/` for its job, and
  the job record.
- A failed job's video is tagged `andaaz-status=failed`; a bucket lifecycle rule deletes it after 7 days.

**Recipe review reasons.** The API now returns `reviewReasons`. The recipe page lists any reason other than
a speech/video conflict, which has its own notice.

**Estimator fixes found while building the sample.**

- A count keeps the piece the cook named: "chaar kaliyan" → 4 cloves (not "4 garlics"); patta → leaves;
  packet → packets. "kali mirch" is still black pepper.
- Liquids (water, milk, oils) stay in ml; density is used only to turn a dry volume into grams.

**Demo seed.** `python -m app.demo.seed --owner <andaaz.ownerId> [--dry-run | --remove]`, with `TABLE_NAME`,
`BUCKET_NAME` and `AWS_REGION` set, adds "Dida's Masoor Dal Tadka" to that cookbook.

- Scripted: the transcript, video notes, ingredient mentions and step wording, i.e. what the AI services
  would return.
- Real: the quote checks, alignment, estimator, family calibration ("katori holds about 150 ml"), draft
  validation and the saved record, all from the pipeline's own code.
- The recipe is flagged `isSample`, labelled "Sample" in the app, and has no video. Re-running keeps one copy.
  The seed refuses to move a sample between cookbooks.

**Security review.**

- `npm audit`: 0 vulnerabilities.
- `pip-audit` on the 48 packages in the Lambda layer: 0 known vulnerabilities.
- All 872 log lines from both functions over 7 days were scanned for transcript words, owner ids, the owner
  header, signed URLs, keys and family notes: none found.
- New IAM permissions are scoped:
  - Query/Scan on the table and GSI2;
  - `transcribe:GetTranscriptionJob`;
  - `s3:PutObjectTagging` on `uploads/*` only.

**Phone QA.** Every screen at 320 px and 375 px, including the live upload → processing → recipe flow in demo
mode: no sideways scroll. Header links, "See all" and the servings buttons were enlarged to at least 40 px.
The header stays on one line at 320 px.

## Known gaps

- MOV uploads: Nova reads them, Transcribe does not.
- A full live run from a real video still waits on the account (below).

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

## Checks run (Phase 8)

- **Local.**
  - 198 backend tests, including the sweeper in every stuck state, the active index, failed-upload tagging,
    full delete cleanup, the seed, and the estimator fixes.
  - Ruff is clean. The frontend's tsc, oxlint and vite build are clean.
- **Live sweeper.**
  - After deploy, the backfill indexed the one job stuck since Phase 2 (QUEUED).
  - The first scheduled sweep failed while DynamoDB was still building the index. It is fixed to skip and
    redeployed.
  - The next sweep re-sent the job's steps once. The restart hit the account's Transcribe block, and the job
    ended FAILED with a plain message.
  - The job left the index, and its video was tagged for 7-day expiry.
  - Later sweeps finish cleanly.
- **Live seed.**
  - Seeding twice kept one sample, and the live API returned it with `isSample`, servings 4, 6 steps and no
    video URL.
  - A stranger got 404.
- **Live delete.**
  - The API delete removed the recipe and the leftover files under `jobs/` and `work/` (1 + 1 → 0 + 0).
  - All test data was removed.

## Checks run (Phase 7)

- `pytest`: 175 passed (20 new), including the **whole pipeline from upload to a recipe read through the API**
  with stand-ins for Transcribe, Nova and both agents, and a real Strands run of the writer on a stubbed client.
- Frontend `tsc -b`, `oxlint`, `vite build`: clean. Demo mode at 375 px: the recipe page shows the corrected amounts.
- **Live on AWS** (synthetic job, deleted afterwards): the writer was refused by Bedrock, fell back to timeline steps,
  saved the recipe and finished the job as NEEDS_REVIEW. The live API returned it with a signed video link, listed
  it, refused a stranger (404), and a duplicate run created nothing. The AWS-connected app rendered it at 375 px.
  This run found a missing `dynamodb:PutItem` permission on the pipeline role, now fixed.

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
