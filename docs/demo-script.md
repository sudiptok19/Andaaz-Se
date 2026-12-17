# Demo video script (under 3:00)

Rules: at most 3 minutes, on YouTube (public or unlisted), and it must **show AWS in use**, not just name it.
Check that the link opens in a signed-out browser before submitting.

Record the app in a phone-sized window (Chrome DevTools → device toolbar → 390 × 844), with the AWS console
in a second tab. Have the cooking clip ready: MP4 or WebM, under 2 minutes, in Hindi/Hinglish, with at least
one ingredient clearly added on camera.

Pick the plan that matches the account when you record.

---

## Plan A — Transcribe and Bedrock are enabled (real end-to-end)

| Time | Screen | Say (roughly) |
|---|---|---|
| 0:00–0:20 | Home screen | "Family recipes live in handfuls, pinches and *andaaz se*. Film Dida cooking and you keep the moment, but not the recipe. Ask an AI and it invents '200 grams'. Andaaz Se doesn't." |
| 0:20–0:40 | Record → pick the clip → spoken language Hindi/Hinglish → "Anything we should know?": "Serves four. Our katori holds about 150 ml." → **Make the recipe →** | "The video goes straight from the phone into a private S3 bucket through a presigned link. No AWS keys in the browser." |
| 0:40–1:10 | Processing screen: stages tick, "What we heard" fills, then "What we saw" | "Amazon Transcribe is listening while Amazon Nova on Bedrock watches the same video from S3, in parallel. These are the real transcript lines and the real video notes, not a fake progress bar." (If it's slow, cut here and say so.) |
| 1:10–1:50 | Recipe: scroll ingredients, tap one with a range, then "Watch this moment" | "Each ingredient keeps the cook's exact words. This one is a range from the family's own katori, with low confidence because the note said 'about'. Every step links to the moment it came from." |
| 1:50–2:05 | An "As spoken" ingredient (mutthi or andaaz se); a "Needs your check" item if there is one | "No universal grams-per-handful. Without a calibration it stays as spoken. When speech and video disagree, we keep both and ask the family. The language model never decides an amount." |
| 2:05–2:20 | **Start cooking** → a step with its looping clip → tap the right side → turn the cook's voice on | "Then you cook from it: one step at a time, Dida's own moment looping above it, hands-free with a tap or 'next' / 'aage'." |
| 2:20–2:50 | AWS console: S3 bucket (private) → DynamoDB job item → CloudWatch log of the pipeline Lambda | "One SAM stack: Lambda and API Gateway, S3, DynamoDB, Transcribe, Nova on Bedrock, and two Strands agents. EventBridge carries Transcribe's result, and a sweeper retries anything that gets stuck." |
| 2:50–3:00 | Cookbook screen | "Andaaz Se. Grandma knows the recipe, and now it's written down." |

---

## Plan B — AI services are still blocked

Be upfront about it once, then show everything that is real.

| Time | Screen | Say (roughly) |
|---|---|---|
| 0:00–0:20 | Home screen | The problem (as in Plan A). |
| 0:20–0:45 | Record → pick the clip → **Make the recipe →**; then the S3 console showing `uploads/<job>/source.mp4` (private) and the DynamoDB job item | "This upload is real: straight from the phone into a private S3 bucket through a presigned link, tracked in DynamoDB." |
| 0:45–1:05 | CloudWatch: the pipeline Lambda log for that job; the job's failed state in the app | "On my new account AWS hasn't enabled Transcribe and Bedrock yet. The pipeline reached them, was refused, and stopped cleanly, telling the user to try again instead of hanging. A sweeper every five minutes makes sure no job hangs." |
| 1:05–1:45 | Cookbook → the **Sample** recipe (seeded with `app.demo.seed`) | "So the rest uses a sample, labelled as one. The transcript is scripted, but every amount was computed by the real estimator. Water: 'teen katori paani' plus the family's 'katori holds about 150 ml' gives about 400 to 500 ml at low confidence. Salt: 'andaaz se' stays as spoken. Garlic: four cloves, stated." |
| 1:45–2:00 | Tap an ingredient's detail; show method, confidence, evidence | The honesty rules: no universal handful, the model never decides an amount, conflicts are kept. |
| 2:00–2:15 | **Start cooking** → tick two items on "Gather these first" → tap the right side twice → back with the arrow | "And then you cook from it. One step at a time, hands-free: tap anywhere, or say 'next' or 'aage'. With a real video, each step loops the moment Dida does it." |
| 2:15–2:45 | Terminal: `pytest -q` → 198 passed; optionally open `tests/test_recipe.py` end-to-end test | "The AI steps are tested end to end, from upload to a saved recipe through the API, with Transcribe and Bedrock stubbed." |
| 2:45–3:00 | Architecture diagram from the README | The AWS services in one sentence each. |

---

## Before recording

- [ ] Clear the demo cookbook, or seed the sample into the browser you're recording (`andaaz.ownerId`).
- [ ] The frontend uses the deployed API (`VITE_API_BASE_URL` set). The "Preview mode" banner must **not** show.
- [ ] Turn off notifications; zoom the browser so the text is readable at 1080p.
- [ ] Do a full timed run-through; cut to under 2:55 to leave a margin.
- [ ] Upload to YouTube as unlisted, then open the link in a private window.
