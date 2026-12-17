"""Phase 3: Transcribe request building, transcript normalisation and the async pipeline."""

import json
import uuid

import boto3
import pytest

from app import config
from app.pipeline import handler as pipeline
from app.transcription.normalise import normalise
from app.transcription.request import build_start_request, user_message_for_failure

BUCKET = "andaaz-test-videos"
TABLE = "andaaz-test"


def _word(content, start, end, conf="0.95", lang=None):
    item = {
        "type": "pronunciation",
        "start_time": str(start),
        "end_time": str(end),
        "alternatives": [{"content": content, "confidence": conf}],
    }
    if lang:
        item["language_code"] = lang
    return item


def _punct(content):
    return {"type": "punctuation", "alternatives": [{"content": content, "confidence": "0.0"}]}


# ---------------------------------------------------------------- request building


class TestStartRequest:
    def _job(self, language, key="uploads/job_x/source.mp4"):
        return {"jobId": "job_" + "a" * 24, "sourceS3Key": key, "language": language}

    def test_auto_uses_language_identification_over_all_offered_languages(self):
        req = build_start_request(self._job("auto"), BUCKET)
        assert req["IdentifyLanguage"] is True
        assert "hi-IN" in req["LanguageOptions"] and "bn-IN" in req["LanguageOptions"]
        assert "LanguageCode" not in req and "IdentifyMultipleLanguages" not in req

    def test_hindi_allows_code_switching_with_english(self):
        req = build_start_request(self._job("hi-IN"), BUCKET)
        assert req["IdentifyMultipleLanguages"] is True
        assert req["LanguageOptions"] == ["hi-IN", "en-IN"]

    def test_bengali_uses_fixed_language_code(self):
        # bn-IN is not supported by multi-language identification.
        req = build_start_request(self._job("bn-IN"), BUCKET)
        assert req["LanguageCode"] == "bn-IN"
        assert "IdentifyLanguage" not in req and "IdentifyMultipleLanguages" not in req

    def test_media_and_output_locations(self):
        req = build_start_request(self._job("hi-IN", key="uploads/job_x/source.webm"), BUCKET)
        assert req["Media"]["MediaFileUri"] == f"s3://{BUCKET}/uploads/job_x/source.webm"
        assert req["MediaFormat"] == "webm"
        assert req["OutputBucketName"] == BUCKET
        assert req["OutputKey"].startswith("work/")
        assert req["TranscriptionJobName"] == "andaaz-job_" + "a" * 24

    def test_mov_failure_gets_a_specific_message(self):
        code, msg = user_message_for_failure("Unsupported media format", "uploads/x/source.mov")
        assert code == "UNSUPPORTED_MOV" and "MP4" in msg


# ---------------------------------------------------------------- normalisation


class TestNormalise:
    def test_splits_on_sentence_end_and_long_pauses(self):
        raw = {
            "results": {
                "transcripts": [{"transcript": "Do mutthi chawal daal do. Ab namak."}],
                "items": [
                    _word("Do", 12.0, 12.2),
                    _word("mutthi", 12.2, 12.6),
                    _word("chawal", 12.6, 13.0),
                    _word("daal", 13.0, 13.3),
                    _word("do", 13.3, 13.5, conf="0.85"),
                    _punct("."),
                    _word("Ab", 20.0, 20.2),  # long pause and new sentence
                    _word("namak", 20.2, 20.6),
                    _punct("।"),
                ],
            }
        }
        out = normalise(raw, "hi-IN")
        segs = out["segments"]
        assert [s["text"] for s in segs] == ["Do mutthi chawal daal do.", "Ab namak।"]
        assert segs[0] == {
            "eventId": "speech-001",
            "startMs": 12000,
            "endMs": 13500,
            "text": "Do mutthi chawal daal do.",
            "language": "hi-IN",
            "speaker": "cook",
            "source": "transcribe",
            "confidence": 0.93,
        }
        assert segs[1]["eventId"] == "speech-002" and segs[1]["startMs"] == 20000
        assert out["durationMs"] == 20600

    def test_pause_alone_starts_new_event(self):
        raw = {"results": {"items": [_word("pehle", 1.0, 1.4), _word("tel", 3.0, 3.3)]}}
        assert [s["text"] for s in normalise(raw, "hi-IN")["segments"]] == ["pehle", "tel"]

    def test_language_switch_starts_new_event(self):
        raw = {
            "results": {
                "items": [
                    _word("thoda", 1.0, 1.3, lang="hi-IN"),
                    _word("namak", 1.3, 1.6, lang="hi-IN"),
                    _word("just", 1.7, 1.9, lang="en-IN"),
                    _word("a", 1.9, 2.0, lang="en-IN"),
                    _word("pinch", 2.0, 2.3, lang="en-IN"),
                ]
            }
        }
        segs = normalise(raw, "hi-IN")["segments"]
        assert [(s["text"], s["language"]) for s in segs] == [("thoda namak", "hi-IN"), ("just a pinch", "en-IN")]

    def test_auto_reports_identified_language(self):
        raw = {
            "results": {
                "language_identification": [{"code": "bn-IN", "score": "0.91"}, {"code": "hi-IN", "score": "0.05"}],
                "items": [_word("ek", 0.5, 0.7), _word("chimti", 0.7, 1.1)],
            }
        }
        out = normalise(raw, "auto")
        assert out["languages"] == ["bn-IN"] and out["segments"][0]["language"] == "bn-IN"

    def test_empty_output(self):
        out = normalise({"results": {"items": [], "transcripts": [{"transcript": ""}]}}, "hi-IN")
        assert out["segments"] == [] and out["durationMs"] == 0


# ---------------------------------------------------------------- pipeline end to end


def _create_queued_job(call, owner, language="hi-IN"):
    body = {"fileName": "dal.mp4", "mimeType": "video/mp4", "fileSize": 1024, "language": language}
    _, created = call("POST /api/jobs", owner, body)
    key = created["upload"]["fields"]["key"]
    boto3.client("s3", region_name="us-east-1").put_object(Bucket=BUCKET, Key=key, Body=b"\0" * 1024, ContentType="video/mp4")
    _, job = call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": created["jobId"]})
    return created["jobId"]


def _item(job_id):
    return boto3.resource("dynamodb", region_name="us-east-1").Table(TABLE).get_item(Key={"PK": f"JOB#{job_id}"})["Item"]


def _transcribe_event(job_id, status="COMPLETED", reason=None):
    detail = {"TranscriptionJobName": f"andaaz-{job_id}", "TranscriptionJobStatus": status}
    if reason:
        detail["FailureReason"] = reason
    return {"source": "aws.transcribe", "detail-type": "Transcribe Job State Change", "detail": detail}


class _FakeTranscribe:
    def __init__(self):
        self.requests = []

    def start_transcription_job(self, **kwargs):
        self.requests.append(kwargs)
        return {"TranscriptionJob": {"TranscriptionJobStatus": "IN_PROGRESS"}}


@pytest.fixture
def fake_transcribe(monkeypatch):
    fake = _FakeTranscribe()
    monkeypatch.setattr("app.transcription.service._transcribe", lambda: fake)
    return fake


@pytest.mark.usefixtures("aws_env")
class TestPipeline:
    def test_complete_hands_job_to_pipeline_once(self, call, owner, pipeline_calls):
        job_id = _create_queued_job(call, owner)
        call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": job_id})  # repeated
        assert pipeline_calls == [job_id]

    def test_start_moves_to_transcribing(self, call, owner, fake_transcribe):
        job_id = _create_queued_job(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)  # retry is a no-op
        assert len(fake_transcribe.requests) == 1
        item = _item(job_id)
        assert item["status"] == "TRANSCRIBING"
        assert item["transcribeJobName"] == f"andaaz-{job_id}"

    def test_completed_event_saves_transcript_and_waits_for_video(self, call, owner, fake_transcribe):
        job_id = _create_queued_job(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        raw = {
            "results": {
                "transcripts": [{"transcript": "Do mutthi chawal."}],
                "items": [_word("Do", 1, 1.2), _word("mutthi", 1.2, 1.5), _word("chawal", 1.5, 2), _punct(".")],
            }
        }
        boto3.client("s3", region_name="us-east-1").put_object(
            Bucket=BUCKET, Key=config.transcribe_output_key(job_id), Body=json.dumps(raw)
        )

        pipeline.lambda_handler(_transcribe_event(job_id), None)
        pipeline.lambda_handler(_transcribe_event(job_id), None)  # duplicate delivery is ignored

        item = _item(job_id)
        assert item["status"] == "ANALYSING_VIDEO"  # joins with the video branch (Phase 4)
        assert item["speechSegmentCount"] == 1
        _, job = call("GET /api/jobs/{jobId}", owner, path={"jobId": job_id})
        assert job["hasTranscript"] is True

        status, transcript = call("GET /api/jobs/{jobId}/transcript", owner, path={"jobId": job_id})
        assert status == 200
        assert transcript["segments"][0]["text"] == "Do mutthi chawal."
        assert transcript["segments"][0]["startMs"] == 1000

        stranger = str(uuid.uuid4())
        assert call("GET /api/jobs/{jobId}/transcript", stranger, path={"jobId": job_id})[0] == 404

    def test_failed_event_marks_job_failed_with_safe_message(self, call, owner, fake_transcribe):
        job_id = _create_queued_job(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        pipeline.lambda_handler(_transcribe_event(job_id, "FAILED", "The audio is shorter than 0.5 seconds (audioTooShort)."), None)
        _, job = call("GET /api/jobs/{jobId}", owner, path={"jobId": job_id})
        assert job["status"] == "FAILED"
        assert job["failedStage"] == "TRANSCRIBING"
        assert "too short" in job["error"]

    def test_no_speech_fails_clearly(self, call, owner, fake_transcribe):
        job_id = _create_queued_job(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        raw = {"results": {"transcripts": [{"transcript": ""}], "items": []}}
        boto3.client("s3", region_name="us-east-1").put_object(
            Bucket=BUCKET, Key=config.transcribe_output_key(job_id), Body=json.dumps(raw)
        )
        pipeline.lambda_handler(_transcribe_event(job_id), None)
        item = _item(job_id)
        assert item["status"] == "FAILED" and item["errorCode"] == "NO_SPEECH"

    def test_unexpected_error_does_not_leave_job_stuck(self, call, owner, fake_transcribe):
        job_id = _create_queued_job(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        # Transcribe "completed" but its output file is missing -> pipeline error
        pipeline.lambda_handler(_transcribe_event(job_id), None)
        item = _item(job_id)
        assert item["status"] == "FAILED" and item["errorCode"] == "PIPELINE_ERROR"

    def test_events_for_other_transcribe_jobs_are_ignored(self):
        assert pipeline.lambda_handler({"source": "aws.transcribe", "detail": {"TranscriptionJobName": "someone-else"}}, None) == {
            "ok": True
        }
