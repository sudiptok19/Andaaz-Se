# Processing pipeline (Phases 3–4)

```
browser ──POST /complete──▶ ApiFunction ──(verified upload, QUEUED)──┬─▶ PipelineFunction {"action":"start"}
                                                                      └─▶ PipelineFunction {"action":"analyse_video"}

speech branch                                         video branch (runs in parallel)
  start Amazon Transcribe  → TRANSCRIBING               Bedrock Converse, Nova 2 Lite reads the video from S3
  EventBridge "Transcribe Job State Change"             forced tool call → schema validation
  normalise → jobs/{id}/transcript.json                 → jobs/{id}/visual.json
  → ANALYSING_VIDEO, then join                          videoStatus = DONE | FAILED, then join

join: when status = ANALYSING_VIDEO and videoStatus is finished → next stage
      (today NEEDS_REVIEW; Phase 5 switches on GENERATING_RECIPE via PIPELINE_LAST_STAGE)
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

## Checks run

- `pytest`: 59 passed (24 new for Phase 4, including a botocore Stubber check that the Converse request matches the
  real Bedrock API shape). `ruff check`: clean. Frontend `tsc -b` and `oxlint`: clean.
- `sam validate --lint`, `sam build`, `sam deploy`: succeeded.
- Live upload on AWS: both branches were invoked; speech was refused by the account block, and the video branch
  correctly stood down because the job had already failed.
- Demo mode at 375 px: "What we saw" renders, no horizontal overflow.
