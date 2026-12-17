# Andaaz Se — submission write-up

*Paste into the Winter Hacks form. Update the "Where it stands" paragraph before submitting.*

## The problem

Most Indian family recipes have never been written down. They live in a grandmother's hands: *do mutthi
chawal* (two fistfuls of rice), *ek chutki haldi* (a pinch of turmeric), *namak andaaz se* (salt by feel).
Filming her cooking keeps the moment but not the recipe. Today's AI tools make it worse in a quieter way:
ask one to "convert this to a recipe" and it confidently writes "200 g rice", a number nobody measured.

## What I built

**Andaaz Se** is a mobile-first web app. Record the cook at the stove and it turns the video into a recipe
that is honest about what it knows.

- It **listens and watches in parallel**: timestamped speech in ten Indian languages, plus what is visibly
  added to the pot.
- It **matches words to moments**. Each ingredient keeps the cook's exact phrase, a link to that moment in
  the video, and a clear status: *stated*, *estimated* (with a range, method and confidence), *as spoken*,
  or *needs a family check* when speech and video disagree.
- **No invented precision.** There is no universal grams-per-handful. A katori or mutthi becomes millilitres
  only when the family says what theirs holds ("our katori is about 150 ml"). "To taste" stays "to taste".
  Every amount comes from a small deterministic estimator, never from the language model.
- It writes **readable steps that cite their sources**. Code rejects any step that sneaks in an amount or
  cites something that doesn't exist.
- **Cook mode** turns the recipe into something you cook from:
  - one big step at a time, with the family's video looping the exact moment that step happens;
  - a checklist of ingredients to gather first, with amounts scaled to your servings;
  - hands-free "next / back / repeat" by voice, in English or Hindi ("aage", "peeche", "dobara"), or a tap
    anywhere;
  - the screen kept awake.
- The design is a bold **neo-brutalist** look made for phones in a kitchen: big targets, no sideways scroll
  at 320 px.

## Where AWS fits

The whole backend is one AWS SAM stack:

- **Amazon S3**: private video storage. Uploads go straight from the phone through presigned POSTs, so no
  AWS credentials ever reach the browser.
- **AWS Lambda + API Gateway (HTTP API)**: the API and the processing pipeline.
- **Amazon Transcribe**: timestamped speech with language identification (Hindi/Hinglish, Bengali, Tamil
  and more).
- **Amazon Bedrock — Amazon Nova 2 Lite**: understands the cooking video directly from S3, and powers two
  **Strands Agents** (AWS's open-source agent SDK). One extracts ingredient mentions, the other writes the
  steps, both with schema-validated structured output.
- **Amazon DynamoDB**: job states, saved recipes, and a sparse index of jobs in progress.
- **AWS Amplify Hosting**: serves the web app over HTTPS.
- **Amazon EventBridge**: Transcribe completion events, plus a 5-minute sweeper that retries or cleanly fails
  stuck jobs.

Every pipeline step is idempotent, using conditional DynamoDB transitions. The speech and video halves run
in parallel and join exactly once. If video analysis fails, the recipe falls back to speech only and says so.

## Where it stands

<!-- Update before submitting. -->
The full stack is deployed and tested live on AWS: upload, private storage, job tracking, the sweeper,
cleanup, the recipe API and the app on a phone. On my new AWS account, Transcribe and Bedrock were still
refused at the account level during the event (`SubscriptionRequiredException` / `Operation not allowed`),
so the AI steps are verified with 198 automated tests (AI calls stubbed) and, on AWS, with synthetic jobs.
The sample recipe in the demo is labelled as a sample. Its transcript is scripted, but every amount in it
comes from the real estimator.

## Challenges

- Python's `\w` splits Hindi words at vowel signs, so the text matching needed Indic-aware word rules.
- "dhai sau gram" means 250 g, not 2.5 g; "do" is "two" unless it ends a sentence ("daal do").
- Strands' dependencies wouldn't build for Lambda on Windows, so I built the layer for Linux arm64 with uv.
- Deciding what *not* to estimate was the real design work.

## AI tools used

- **Claude Code** (Anthropic): coding assistant for implementation, tests and documentation.
- **Google Stitch**: first drafts of the UI screens, rebuilt by hand in React and Tailwind.
- In the product itself: Amazon Nova 2 Lite on Amazon Bedrock, through Strands Agents.

Live app: https://andaaz-se.amplify.app · Repository: https://github.com/sudiptok19/Andaaz-Se · Demo video: `<YouTube URL>`
