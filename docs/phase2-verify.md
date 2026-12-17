# Phase 2 — upload backend: setup and manual verification

Phase 2 acceptance (playbook §10): **a real video uploads to a private S3 bucket and the job status persists.**

## What gets created in your AWS account

One CloudFormation stack, `andaaz-se`, in `us-east-1`:

| Resource | Purpose | Cost at hackathon scale |
|---|---|---|
| S3 bucket | Private video storage. Public access blocked, encrypted, HTTPS only | Cents per GB-month |
| DynamoDB table (on-demand) | Job + recipe records | Free tier / fractions of a cent |
| Lambda function (arm64, 256 MB) | The HTTP API | Free tier |
| API Gateway HTTP API | Public endpoint for the web app, throttled to 10 req/s | Free tier for 12 months, then ~$1 per million requests |
| CloudWatch log group (14-day retention) | API logs | Cents |

Nothing in Phase 2 calls Transcribe or Bedrock.

## One-time setup (PowerShell)

```powershell
winget install Python.Python.3.12
winget install Amazon.AWSCLI
winget install Amazon.SAM-CLI
```

If the SAM installer fails (Windows error 1603), install SAM CLI into a project-local venv instead (no admin needed):

```powershell
py -3.12 -m venv .venv-tools
.venv-tools\Scripts\python -m pip install aws-sam-cli
```

Then use `.venv-tools\Scripts\sam.exe` wherever this guide says `sam`.

Open a new terminal, then:

```powershell
aws configure
```

Use an IAM user's access key (not the root account's). Region: `us-east-1`. Output: `json`.

## Run the backend tests (no AWS needed — uses moto)

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check .
```

## Deploy

From the repository root:

```powershell
.\scripts\build-layer.ps1   # Phase 5+: Strands dependency layer for Linux arm64
sam validate --lint
sam build
sam deploy
```

The layer script needs `uv` in `.venv-tools` (`.venv-tools\Scripts\python -m pip install uv`). SAM's own
dependency resolver cannot be used on Windows: it resolves for the build machine and pulls in `pywin32`.

`sam deploy` shows the change set and asks before creating anything. Copy the **ApiUrl** output.

## Point the frontend at AWS

```powershell
Copy-Item frontend\.env.example frontend\.env.local
```

Set `VITE_API_BASE_URL` in `frontend\.env.local` to the ApiUrl, then restart `npm run dev`. The black "Preview mode" strip disappears when the app is using AWS.

## Deployed (2026-12-17)

Stack `andaaz-se` in us-east-1. Verified: a 2 MB upload landed at `uploads/job_…/source.mp4` (SSE AES256), anonymous GET returned 403, the job item became `QUEUED` with its TTL removed, CORS preflight allows only http://localhost:5173.

## Manual verification checklist

1. Open http://localhost:5173/new, choose a short cooking video, press **Make the recipe**.
2. The progress bar moves with real bytes; the page then opens `/processing/job_…` showing **In the queue**.
3. Refresh the processing page — the status is still **In the queue** (persisted in DynamoDB).
4. In the S3 console, the bucket contains `uploads/job_…/source.mp4`. The **Permissions** tab shows "Block all public access: On".
5. Try opening the object's S3 URL directly in a browser — it must return **Access Denied**.
6. In DynamoDB → Explore items, the `JOB#job_…` item has `status = QUEUED` and no `ttl`.
7. `/library` loads with an empty cookbook (recipes arrive in Phase 7).

Processing stops at QUEUED until Phase 3 adds Amazon Transcribe.

## Tear down (when finished with the hackathon)

Empty the bucket first, then:

```powershell
sam delete
```
