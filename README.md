# Andaaz Se

**Grandma knows the recipe. Andaaz Se writes it down — without pretending to know more than she said.**

Family recipes live in handfuls, pinches and *andaaz se* ("by feel"). Record the cook at the stove, and
Andaaz Se turns the video into a recipe anyone can follow: ingredients, steps and amounts, each one traced
back to what the cook said and what the camera saw. When an amount can't honestly be worked out, it stays
exactly as spoken.

Built for the WeMakeDevs × AWS **Winter Hacks** (Dec 17–20, 2026).

**Live app:** https://andaaz-se.amplify.app (open it on a phone)

<!-- STATUS: update this block if AWS enables Transcribe and Bedrock on the account -->
> **Status (Dec 17, 2026).** The full stack is deployed on AWS and tested live up to the AI calls. Amazon
> Transcribe and Amazon Bedrock are still refused at the account level (`SubscriptionRequiredException`,
> `Operation not allowed`). The pipeline handles that safely (the job fails with a clear message), but a
> complete run from a real video is waiting on AWS. Everything after the AI calls is tested with stand-ins
> and, on AWS, with synthetic jobs. See [Known limitations](#known-limitations).

## What it does

1. **Record or upload** a cooking video on a phone (up to 10 min, 300 MB; MP4, MOV, WebM). Hindi/Hinglish,
   Bengali, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Punjabi, English (India), or auto-detect.
2. **Listen and watch at the same time.** Amazon Transcribe produces timestamped speech, and Amazon Nova
   (Bedrock) describes what is visibly added to the pot, without measuring anything.
3. **Match the two.** A Strands agent picks out each ingredient mention, quoting the transcript word for word.
   Code checks every quote and lines speech up with video moments. Where they disagree, both are kept and
   the recipe asks the family to check.
4. **Estimate honestly.** A deterministic estimator, not the model, decides every amount:

   | The cook said | Andaaz Se shows |
   |---|---|
   | "dhai sau gram atta" | 250 g · stated |
   | "do measuring cup paani" | ≈ 470–500 ml · estimate, medium confidence |
   | "do katori" + family note "our katori holds 150 ml" | ≈ 300 ml · from your family's calibration |
   | "do mutthi chawal" (no calibration) | *do mutthi chawal* · as spoken |
   | "namak andaaz se" | *namak andaaz se* · to taste |

   There is no universal grams-per-handful. A handful, pinch or "small bowl" is only converted when the family
   says what theirs holds.
5. **Write the recipe.** A second Strands agent writes plain steps. Each step must cite the speech lines,
   ingredients or video moments it came from, and steps that sneak in amounts are rejected. If the writer
   fails, steps are drafted from the timeline instead and the recipe is flagged for a check.
6. **Keep it.** Recipes are saved in a private cookbook with the original video (short-lived signed links only).
   Every ingredient shows the cook's own words, the method, the confidence and a "watch this moment" link.
7. **Cook from it.** Cook mode fills the screen for the kitchen:
   - It starts with a "gather these first" checklist, with amounts for the servings you picked.
   - Then it shows one big step at a time, looping the stretch of the family's video where that step happens.
   - The cook's quote and the ingredients for that step sit underneath.
   - Move on by tapping anywhere (right side for next, left for back), with the arrow keys, or with your voice:
     "next", "back", "repeat", or "aage", "peeche", "dobara".
   - The screen stays awake where the browser allows it, and your place survives a reload.

## Screens

<table>
  <tr>
    <td><img src="docs/screenshots/1-home.jpg" width="180" alt="Home screen"></td>
    <td><img src="docs/screenshots/2-record.jpg" width="180" alt="Record or upload a video"></td>
    <td><img src="docs/screenshots/3-processing.jpg" width="180" alt="Processing: listening, watching, writing"></td>
    <td><img src="docs/screenshots/4-recipe-amounts.jpg" width="180" alt="Ingredients: estimate, stated, as spoken"></td>
    <td><img src="docs/screenshots/5-recipe-as-spoken.jpg" width="180" alt="Ingredients kept as spoken"></td>
  </tr>
  <tr>
    <td>Home</td><td>Record or upload</td><td>Real stages, no fake bar</td>
    <td>Estimate · stated · as spoken</td><td>The cook's words, kept</td>
  </tr>
</table>

*Captured in preview mode (sample data) at 390 px wide.*

## Architecture

```mermaid
flowchart LR
  AMP["AWS Amplify Hosting<br/>static site"] -.->|serves the app| Phone
  Phone["Phone browser<br/>React PWA"] -->|"HTTPS: API Gateway HTTP API"| API["API Lambda"]
  Phone -->|"presigned POST (15 min)"| S3[("S3, private<br/>videos + artefacts")]
  API --> DDB[("DynamoDB<br/>jobs + recipes")]
  API -->|async invoke| P["Pipeline Lambda<br/>Strands Agents layer"]
  P -->|start job| TR["Amazon Transcribe"]
  TR -->|"EventBridge: job finished"| P
  P -->|"Converse, video from S3"| NOVA["Bedrock: Amazon Nova 2 Lite"]
  P -->|"Strands agents"| NOVA
  P --> S3
  P --> DDB
  SCHED["EventBridge schedule<br/>every 5 min"] -->|sweep| P
```

Full data flow, job states, storage layout, security and costs: **[docs/architecture.md](docs/architecture.md)**.
Pipeline rules and estimation details: [docs/pipeline.md](docs/pipeline.md).

### AWS services and why

| Service | Used for |
|---|---|
| **Amazon S3** | Private video storage (public access blocked, encrypted, HTTPS only); presigned upload and playback links |
| **AWS Lambda** (Python 3.12, arm64) | The HTTP API and the processing pipeline |
| **Amazon API Gateway** (HTTP API) | Public API for the web app, throttled |
| **Amazon DynamoDB** (on-demand) | Job status and saved recipes; a sparse index of jobs in progress |
| **Amazon Transcribe** | Timestamped speech in Indian languages, with language detection |
| **Amazon Bedrock — Amazon Nova 2 Lite** | Video understanding (straight from S3) and the reasoning agents |
| **Strands Agents** (AWS open source) | Mention extraction and step writing, with structured output and tools |
| **Amazon EventBridge** | Transcribe completion events; the 5-minute sweeper schedule |
| **AWS Amplify Hosting** | Serves the built web app over HTTPS, with its managed firewall |
| **AWS SAM** | One template for the backend stack |
| **Amazon CloudWatch** | Structured JSON logs, 14-day retention |

## Repository

```
frontend/        React 19 + Vite + Tailwind v4 + TypeScript, mobile-first neo-brutalist UI
backend/app/     Lambda code: api, jobs, transcription, video_analysis, reasoning, estimation, recipe, pipeline, demo
backend/tests/   198 tests (pytest + moto; AI calls are stubbed)
infrastructure/  template.yaml (AWS SAM)
scripts/         build-layer.ps1 (Strands layer for Linux arm64)
docs/            architecture, pipeline rules, demo script, write-up
```

## Run it

### 1. Frontend only, on sample data (no AWS)

```powershell
cd frontend
npm install
npm run dev
```

With `VITE_API_BASE_URL` empty the app runs on built-in sample recipes and a simulated pipeline, with a
"Preview mode · sample data" banner.

### 2. Backend tests (no AWS)

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check .
```

### 3. Deploy to your AWS account

Needs Python 3.12, the AWS CLI configured with an IAM user (not root), [uv](https://docs.astral.sh/uv/),
and the AWS SAM CLI. In the AWS account, enable Amazon Transcribe and access to Amazon Nova in Bedrock
(`us-east-1`).

```powershell
.\scripts\build-layer.ps1
sam validate --lint -t infrastructure/template.yaml
sam build -t infrastructure/template.yaml
sam deploy --guided
```

Then copy `frontend/.env.example` to `frontend/.env.local`, set `VITE_API_BASE_URL` to the stack's `ApiUrl`
output, and run `npm run dev`. The API and the bucket accept only the origins listed in the `AllowedOrigin`
parameter (comma-separated; default `http://localhost:5173`).

### 4. Host the web app on AWS Amplify

From `frontend/` (the app is defined in `frontend/amplify.jsonc`, with the single-page-app fallback on):

```powershell
npm run build                            # bakes VITE_API_BASE_URL from .env.local into dist/
aws amplifygen3 deploy --prebuilt        # deploys dist/ to the preview environment and prints its URL
aws amplifygen3 deploy --prebuilt -e production   # the public site, once preview looks right
```

Add the printed URL to `AllowedOrigin` (in `samconfig.toml`) and run `sam deploy` again, or the browser
can't call the API or upload. The Amplify Basic plan is $0 a month.

Optional sample recipe, for a demo before the AI services are on:

```powershell
cd backend
$env:TABLE_NAME='<AppTable name>'; $env:BUCKET_NAME='<VideoBucket name>'; $env:AWS_REGION='us-east-1'
.venv\Scripts\python -m app.demo.seed --owner <andaaz.ownerId from the browser's localStorage>
```

It is labelled "Sample" in the app. `--remove` deletes it.

## Honesty rules the code enforces

- The cook's original phrase is always kept, word for word, and quotes are checked against the transcript.
- Every amount carries a status (stated / estimated / not estimated / conflicted), a method, a confidence and
  its evidence. A schema validator rejects anything else.
- No fixed grams-per-handful, pinch or bowl. Those become amounts only from the family's own calibration.
- Weight from volume only where a verified density exists (four King Arthur rows and the physical density of
  common liquids); liquids stay in ml.
- The video model is told not to measure, and any measurement in its output is dropped.
- Speech and video that disagree are never silently merged.
- No fake progress: the processing screen shows real stages, the real transcript and the real video notes.

## Security and privacy

- No AWS credentials in the browser. Uploads use presigned POSTs limited to one key, type and size.
- The bucket is private; video playback uses links that expire.
- Each browser gets a random owner id (no accounts). Other owners get 404 for your jobs and recipes.
- Logs carry ids and counts only; a scan of the deployed logs found no transcript text, owner ids or links.
- Deleting a recipe removes its video, transcript, analysis files and job record. Failed jobs' videos expire
  after 7 days.
- IAM is per function and scoped to this stack's table, bucket prefixes and Amazon Nova models.
- Cook mode's voice commands are off until you tap the microphone. They use the browser's own speech service,
  which in Chrome sends the audio to Google; the app says so while it listens. Only short commands are acted on.

## Known limitations

- **AI services blocked on the account** (see Status). The pipeline is wired and deployed, but a live
  run from a real video still needs Transcribe and Bedrock enabled.
- **Amounts are estimates, not measurements.** Video can't weigh food. Counted items ("do pyaaz") stay counts.
  Handfuls and bowls need the family's calibration, and confidence stays low when that calibration is approximate.
- MOV works for video analysis, but Amazon Transcribe doesn't accept it; record MP4 or WebM for speech.
- The owner id lives in one browser; clearing site data loses access to that cookbook. There is no sign-in.
- Only refined flour, gram flour, butter and cashews have verified weight-per-cup figures. Other dry ingredients are shown by volume.
- Cook mode's voice commands need a browser with speech recognition (Chrome, Edge, Safari); Firefox gets tap
  and keyboard only. Keeping the screen awake needs the Screen Wake Lock API and may be refused in battery saver.

## Credits

- Built with **Claude Code** (Anthropic's Claude) as the AI coding assistant.
- UI design drafted in **Google Stitch**, then rebuilt by hand in React and Tailwind.
- Weight-per-cup figures: King Arthur Baking's ingredient weight chart (only rows checked verbatim).
- Fonts: Space Grotesk, DM Sans, DM Mono (SIL Open Font License, via Fontsource). Icons: Lucide (ISC).
- Libraries: React, React Router, Vite, Tailwind CSS, boto3, pydantic, Strands Agents, moto, pytest, ruff, oxlint.
