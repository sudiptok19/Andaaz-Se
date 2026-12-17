# Andaaz Se — architecture

A serverless pipeline on AWS, defined in one AWS SAM template (`infrastructure/template.yaml`), region `us-east-1`.

## Components

```mermaid
flowchart TB
  subgraph Browser["Phone browser (React PWA)"]
    UI["Record · Processing · Recipe · Cookbook"]
  end
  AMP["AWS Amplify Hosting<br/>static site, HTTPS, managed firewall"] -.->|"serves the app"| UI

  subgraph AWS["AWS account (one SAM stack)"]
    APIGW["API Gateway HTTP API<br/>CORS + throttling"]
    API["API Lambda<br/>256 MB, arm64"]
    PIPE["Pipeline Lambda<br/>1024 MB, 300 s, arm64<br/>+ Strands Agents layer"]
    DDB[("DynamoDB, on-demand<br/>JOB# and RECIPE# items<br/>GSI1: cookbook · GSI2: jobs in progress")]
    S3[("S3, private<br/>uploads/ · work/ · jobs/")]
    TR["Amazon Transcribe"]
    BR["Amazon Bedrock<br/>Amazon Nova 2 Lite"]
    EB["EventBridge<br/>Transcribe events · 5-min schedule"]
  end

  UI -->|"JSON over HTTPS, x-owner-id"| APIGW --> API
  UI -->|"presigned POST / signed GET"| S3
  API --> DDB
  API -->|"async invoke: start + analyse_video"| PIPE
  PIPE --> TR
  TR --> EB -->|"job finished"| PIPE
  EB -->|"sweep"| PIPE
  PIPE -->|"Converse: video from S3"| BR
  PIPE -->|"Strands agents: Converse"| BR
  PIPE --> S3
  PIPE --> DDB
  PIPE -->|"async self-invoke: reconcile, write_recipe"| PIPE
```

## Data flow

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant A as API Lambda
  participant S as S3
  participant D as DynamoDB
  participant P as Pipeline Lambda
  participant T as Transcribe
  participant N as Nova (Bedrock)

  B->>A: POST /api/jobs (file name, type, size, language, family note)
  A->>D: JOB item, UPLOAD_PENDING (expires in 24 h if never uploaded)
  A-->>B: presigned POST, 15 min, one key, exact type, size cap
  B->>S: upload video to uploads/{job}/source.ext
  B->>A: POST /api/jobs/{job}/complete
  A->>S: HEAD: object exists, size and type match
  A->>D: UPLOAD_PENDING → QUEUED (conditional: once only)
  A->>P: invoke start, invoke analyse_video
  par speech
    P->>T: StartTranscriptionJob (QUEUED → TRANSCRIBING)
    T-->>P: EventBridge "Transcribe Job State Change"
    P->>S: jobs/{job}/transcript.json (timestamped lines)
    P->>D: TRANSCRIBING → ANALYSING_VIDEO
  and video
    P->>N: Converse with the S3 video, forced record_observations tool
    P->>S: jobs/{job}/visual.json (measurements dropped)
  end
  P->>D: join: both halves done → GENERATING_RECIPE
  P->>P: reconcile (Strands mention agent, alignment, estimator)
  P->>S: reconciled.json, estimates.json
  P->>P: write_recipe (Strands writer, validation)
  P->>D: RECIPE item; job → COMPLETED or NEEDS_REVIEW
  loop every 2.5 s while processing
    B->>A: GET /api/jobs/{job} (+ /transcript, /observations when ready)
  end
  B->>A: GET /api/recipes/{recipe} (signed video link, 15 min)
```

The speech and video halves run in parallel. Whichever finishes second does the join, using a conditional
DynamoDB update, so the join happens exactly once. If the video half fails, the recipe is made from speech
alone and says so.

## Job states

```mermaid
stateDiagram-v2
  [*] --> UPLOAD_PENDING
  UPLOAD_PENDING --> QUEUED: upload confirmed
  QUEUED --> TRANSCRIBING
  TRANSCRIBING --> ANALYSING_VIDEO: transcript saved
  ANALYSING_VIDEO --> GENERATING_RECIPE: video done or failed
  GENERATING_RECIPE --> COMPLETED
  GENERATING_RECIPE --> NEEDS_REVIEW: conflicts, unsure amounts, or timeline steps
  QUEUED --> FAILED
  TRANSCRIBING --> FAILED
  ANALYSING_VIDEO --> FAILED
  GENERATING_RECIPE --> FAILED
```

Every change is a guarded conditional update (`transition(job, from=[...], to=...)`). A duplicate event,
retry or second click cannot move a job twice. Long steps also take a claim (`videoStartedAt`,
`reconcileStartedAt`, `recipeStartedAt`) that a stale run can't override. A failed job keeps `failedStage`
and a plain-language message.

**Sweeper.** Every 5 minutes it reads the sparse `GSI2` index (only jobs in progress) and re-sends a lost
step, up to twice per job, before failing it. It replays a lost Transcribe event and moves a dead video
branch to speech-only. Details: [pipeline.md](pipeline.md#hardening-phase-8).

## Inside the recipe step

```mermaid
flowchart LR
  TX["transcript lines"] --> AG["Strands agent<br/>mention extraction<br/>(structured output)"]
  AG --> VM["validate_mentions<br/>quotes must match the transcript"]
  VIS["video observations"] --> AL
  VM --> AL["align_events<br/>speech ↔ video, within time windows<br/>conflicts kept, repeats merged"]
  AL --> QP["classify_quantity<br/>stated · utensil · handful · pinch · count · to taste"]
  NOTE["family note<br/>'katori holds 150 ml'"] --> CAL["calibration"]
  QP --> EST["estimator<br/>deterministic, no model"]
  CAL --> EST
  REF["reference: measuring cups, verified densities"] --> EST
  EST --> SCH["schema validator<br/>status + method + confidence + evidence"]
  SCH --> WR["Strands writer<br/>steps must cite sources"]
  WR --> VD["validate_draft<br/>no amounts in steps, times from citations"]
  VD --> REC["recipe"]
```

The language model never produces an amount. It only finds mentions and words steps, and code checks both
against the evidence. Model output is validated with pydantic schemas and gets one correction round; if
it still fails, the job takes a safe fallback (speech-only, timeline steps) or fails clearly.

## Storage

| Where | What | Lifetime |
|---|---|---|
| `s3://…/uploads/{job}/source.{ext}` | the family's video | until the recipe is deleted; 7 days if the job failed |
| `s3://…/work/{job}/transcribe/raw.json` | raw Transcribe output | 7 days (lifecycle) |
| `s3://…/jobs/{job}/transcript.json` | cleaned, timestamped speech lines | until the recipe is deleted |
| `s3://…/jobs/{job}/visual.json` | Nova's observations | until the recipe is deleted |
| `s3://…/jobs/{job}/reconciled.json`, `estimates.json` | matched events and amounts | until the recipe is deleted |
| DynamoDB `JOB#{job}` | status, stage, counts, error | 24 h if never uploaded; else until the recipe is deleted |
| DynamoDB `RECIPE#{recipe}` | the recipe (GSI1 = owner's cookbook, newest first) | until deleted |

## Security

- **No credentials in the browser.** The browser only ever gets presigned S3 URLs: a POST pinned to one
  key, the declared type and a size range, valid 15 minutes, and GET links for playback, valid 15 minutes.
- **Private bucket.** Public access is blocked, objects are encrypted, and a bucket policy denies non-HTTPS
  requests.
- **Ownership.** Each browser holds a random UUIDv4 owner id, sent as `x-owner-id`. Every read and delete
  checks it and returns 404 to anyone else. This is a no-account demo model, not authentication.
- **Least privilege.** Each Lambda has its own role:
  - the API can touch only this table and this bucket;
  - the pipeline can call `bedrock:InvokeModel` only on Amazon Nova models and invoke only itself;
  - the pipeline can tag only `uploads/*` objects.
- **CORS.** The API and the bucket accept browser requests only from the origins in the `AllowedOrigin`
  parameter: the Amplify site and the local dev server.
- **Input limits.** 300 MB and 10 minutes per video, an allow-list of types and languages, ID formats
  checked, and an API throttle of 10 requests per second (burst 20).
- **Logs.** Structured JSON with ids and counts, never transcript text, family notes, owner ids or signed
  URLs; 14-day retention.
- **Supply chain.** `npm audit` and `pip-audit` on the Lambda layer: no known vulnerabilities (Dec 17, 2026).

## Cost at hackathon scale

The web app is on Amplify's Basic plan ($0 a month, never billed). The rest is pay-per-use, and nothing runs idle except the 5-minute sweeper (≈ 8,600 small Lambda runs a
month, inside the free tier). Per 5-minute video, the main costs are Transcribe (per second of audio) and
Nova 2 Lite tokens for the video and the two agents: cents, not dollars. The S3 and DynamoDB costs are
negligible.

## Why these choices

- **Lambda + EventBridge instead of Step Functions.** The pipeline has four steps, and the conditional
  transitions already give idempotency and exactly-once joins. A state machine would add a service
  without changing behaviour. A job is easy to inspect in a single DynamoDB item.
- **Nova reads the video straight from S3.** No frame extraction, no ffmpeg layer, no extra storage.
- **Strands for the two language tasks only.** Structured output plus a lexicon tool. Everything that must be
  exact (quotes, timing, amounts) is plain code with tests.
- **Strands as a Lambda layer, built for Linux arm64 with uv.** SAM's own dependency build fails on Windows.
