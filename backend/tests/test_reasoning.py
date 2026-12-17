"""Phase 5: quantity phrases, ingredient lexicon, agent output checks, alignment and the reconcile step."""

import json

import boto3
import pytest
from botocore.stub import Stubber

from app import config
from app.pipeline import handler as pipeline
from app.reasoning import agent, lexicon
from app.reasoning.agent import Mention, Mentions, find_verbatim, validate_mentions
from app.reasoning.align import align_events, group_visual
from app.reasoning.quantity_phrase import classify_quantity

BUCKET = "andaaz-test-videos"
TABLE = "andaaz-test"


# ---------------------------------------------------------------- quantity phrases


class TestQuantityPhrase:
    @pytest.mark.parametrize(
        "phrase, cls, amount, unit",
        [
            ("do mutthi", "handful", (2, 2), "handful"),
            ("a handful", "handful", (1, 1), "handful"),
            ("ek chutki", "pinch", (1, 1), "pinch"),
            ("aadha kilo", "standard_measure", (0.5, 0.5), "kg"),
            ("dhai sau gram", "standard_measure", (250, 250), "g"),
            ("200g", "standard_measure", (200, 200), "g"),
            ("ek measuring cup", "standard_measure", (1, 1), "cup"),
            ("2-3 cups", "utensil_measure", (2, 3), "cup"),
            ("do teen chammach", "utensil_measure", (2, 3), "spoon"),
            ("sawa do katori", "utensil_measure", (2.25, 2.25), "katori"),
            ("1 tsp", "utensil_measure", (1, 1), "tsp"),
            ("do pyaaz", "count", (2, 2), "piece"),
        ],
    )
    def test_classifies_without_converting(self, phrase, cls, amount, unit):
        r = classify_quantity(phrase)
        assert r["phrase"] == phrase  # the cook's words are kept unchanged
        assert r["quantityClass"] == cls and r["unit"] == unit
        assert (r["amount"]["min"], r["amount"]["max"]) == amount

    @pytest.mark.parametrize("phrase", ["thoda sa", "swaad anusaar", "to taste", "andaaz se", "a little", "স্বাদ মতো একটু"])
    def test_vague_amounts_stay_qualitative(self, phrase):
        r = classify_quantity(phrase)
        assert r["quantityClass"] == "qualitative" and r["amount"] is None

    def test_no_phrase(self):
        assert classify_quantity("")["quantityClass"] == "none"

    def test_never_outputs_grams_for_a_handful(self):
        r = classify_quantity("do mutthi")
        assert r["unit"] == "handful" and "g" not in (r["unit"] or "")


# ---------------------------------------------------------------- lexicon


class TestLexicon:
    @pytest.mark.parametrize(
        "phrase, canonical",
        [
            ("chawal", "rice"),
            ("চাল", "rice"),
            ("basmati chawal", "basmati rice"),
            ("sarson ka tel", "mustard oil"),  # longest alias wins over "tel"
            ("tel", "oil"),
            ("haldi powder", "turmeric"),
            ("हल्दी", "turmeric"),
            ("lal mirch", "red chilli powder"),
            ("kancha lanka", "green chilli"),
            ("namak", "salt"),
        ],
    )
    def test_lookup(self, phrase, canonical):
        assert lexicon.lookup(phrase) == canonical

    def test_unknown_word_is_not_guessed(self):
        assert lexicon.lookup("xylophone") is None

    def test_family_matching(self):
        assert lexicon.same_ingredient("rice", "basmati rice")
        assert lexicon.same_ingredient("lentils", "toor dal")
        assert not lexicon.same_ingredient("toor dal", "masoor dal")
        assert not lexicon.same_ingredient("salt", "sugar")

    def test_tool_keeps_original(self):
        out = lexicon.normalise_ingredient("Chawal", "hi-IN")
        assert out == {"original": "Chawal", "language": "hi-IN", "canonicalName": "rice", "known": True, "parent": None}


# ---------------------------------------------------------------- agent output checks

TRANSCRIPT = {
    "segments": [
        {
            "eventId": "speech-001",
            "startMs": 2000,
            "endMs": 5000,
            "text": "Pehle kadhai mein thoda sa tel garam karo.",
            "language": "hi-IN",
        },
        {"eventId": "speech-002", "startMs": 10000, "endMs": 13000, "text": "Ab do mutthi chawal daal do.", "language": "hi-IN"},
        {"eventId": "speech-003", "startMs": 20000, "endMs": 23000, "text": "Haldi ek chutki, aur namak andaaz se.", "language": "hi-IN"},
        {"eventId": "speech-004", "startMs": 30000, "endMs": 32000, "text": "Yeh bhi daal do.", "language": "hi-IN"},
    ]
}


def _visual(obs_id, start, candidates, action="added_to_pot", end=None, occlusion="none"):
    return {
        "observationId": obs_id,
        "timestampMs": start,
        "endMs": end if end is not None else start + 2000,
        "ingredientCandidates": candidates,
        "action": action,
        "actionDescription": f"{action} {' or '.join(candidates)}",
        "visibleQuantityCue": None,
        "occlusion": occlusion,
        "limitations": ["no reliable mass measurement from video"],
        "source": "nova_video_analysis",
    }


class TestValidateMentions:
    def test_find_verbatim_returns_the_transcript_spelling(self):
        assert find_verbatim("DO MUTTHI", "Ab do mutthi chawal daal do.") == "do mutthi"
        assert find_verbatim("chutki aur", "Haldi ek chutki, aur namak") == "chutki, aur"
        assert find_verbatim("chaawal", "Ab do mutthi chawal daal do.") is None

    def test_find_verbatim_in_native_scripts(self):
        assert find_verbatim("हल्दी", "अब एक चुटकी हल्दी डालो।") == "हल्दी"
        assert find_verbatim("এক চিমটি", "তারপর এক চিমটি নুন দাও") == "এক চিমটি"
        assert find_verbatim("हल", "अब एक चुटकी हल्दी डालो।") is None  # no partial-word matches
        assert classify_quantity("एक चुटकी")["quantityClass"] == "pinch"
        assert lexicon.lookup("নুন") == "salt"

    def test_quoted_words_must_be_in_the_transcript(self):
        raw = Mentions(
            mentions=[
                Mention(speechEventId="speech-002", ingredientWords="chawal", quantityWords="do mutthi", canonicalName="rice"),
                Mention(speechEventId="speech-002", ingredientWords="basmati", canonicalName="rice"),  # not said
                Mention(speechEventId="speech-009", ingredientWords="ghee", canonicalName="ghee"),  # no such line
            ]
        )
        valid, errors = validate_mentions(raw, TRANSCRIPT, [])
        assert [m["spokenName"] for m in valid] == ["chawal"]
        assert valid[0]["quantity"]["quantityClass"] == "handful"
        assert len(errors) == 2

    def test_invented_quantity_is_dropped_but_ingredient_kept(self):
        raw = Mentions(
            mentions=[Mention(speechEventId="speech-002", ingredientWords="chawal", quantityWords="200 grams", canonicalName="rice")]
        )
        valid, errors = validate_mentions(raw, TRANSCRIPT, [])
        assert valid[0]["quantity"]["quantityClass"] == "none"
        assert "200 grams" in errors[0]

    def test_off_by_one_line_is_corrected(self):
        raw = Mentions(mentions=[Mention(speechEventId="speech-001", ingredientWords="chawal", canonicalName="rice")])
        valid, _ = validate_mentions(raw, TRANSCRIPT, [])
        assert valid[0]["speechEventId"] == "speech-002"

    def test_pronoun_needs_a_video_reference(self):
        obs = [_visual("visual-004", 31000, ["cumin"])]
        bare = Mentions(mentions=[Mention(speechEventId="speech-004", ingredientWords="Yeh", canonicalName="cumin")])
        assert validate_mentions(bare, TRANSCRIPT, obs)[0] == []
        pinned = Mentions(
            mentions=[Mention(speechEventId="speech-004", ingredientWords="Yeh", canonicalName="cumin", visualRef="visual-004")]
        )
        valid, _ = validate_mentions(pinned, TRANSCRIPT, obs)
        assert valid[0]["canonicalName"] == "cumin" and valid[0]["visualRef"] == "visual-004"

    def test_lexicon_overrides_the_model_name(self):
        raw = Mentions(mentions=[Mention(speechEventId="speech-003", ingredientWords="Haldi", canonicalName="saffron")])
        valid, _ = validate_mentions(raw, TRANSCRIPT, [])
        assert valid[0]["canonicalName"] == "turmeric" and valid[0]["canonicalSource"] == "lexicon"


# ---------------------------------------------------------------- alignment


def _mention(seg_id, start, canonical, spoken=None, quantity=None, visual_ref=None):
    return {
        "speechEventId": seg_id,
        "startMs": start,
        "endMs": start + 2000,
        "excerpt": f"line {seg_id}",
        "spokenName": spoken or canonical,
        "canonicalName": canonical,
        "canonicalSource": "lexicon",
        "quantity": classify_quantity(quantity),
        "visualRef": visual_ref,
    }


class TestAlign:
    def test_consecutive_frames_of_one_pour_are_one_event(self):
        obs = [
            _visual("visual-001", 10000, ["rice"]),
            _visual("visual-002", 12500, ["basmati rice"]),
            _visual("visual-003", 30000, ["rice"]),
        ]
        groups = group_visual(obs)
        assert [g["observationRefs"] for g in groups] == [["visual-001", "visual-002"], ["visual-003"]]

    def test_speech_and_video_merge_into_one_event(self):
        obs = [_visual("visual-001", 11000, ["rice"]), _visual("visual-002", 13000, ["rice"])]
        out = align_events([_mention("speech-002", 10000, "rice", "chawal", "do mutthi")], obs)
        [ev] = out["ingredientEvents"]
        assert ev["matchStatus"] == "matched" and ev["originalExpression"] == "do mutthi"
        assert [r["ref"] for r in ev["evidenceRefs"]] == ["speech-002", "visual-001", "visual-002"]

    def test_repeated_mention_of_one_addition_is_not_counted_twice(self):
        obs = [_visual("visual-001", 11000, ["rice"])]
        mentions = [_mention("speech-002", 10000, "rice", "chawal", "do mutthi"), _mention("speech-003", 14000, "rice", "chawal")]
        [ev] = align_events(mentions, obs)["ingredientEvents"]
        assert ev["mergedMentions"] == 2 and ev["originalExpression"] == "do mutthi"

    def test_two_real_additions_stay_two(self):
        obs = [_visual("visual-001", 5000, ["salt"]), _visual("visual-002", 120000, ["salt"])]
        mentions = [_mention("speech-001", 4000, "salt", "namak", "thoda"), _mention("speech-009", 119000, "salt", "namak", "thoda aur")]
        events = align_events(mentions, obs)["ingredientEvents"]
        assert [e["matchStatus"] for e in events] == ["matched", "matched"]

    def test_disagreement_is_conflicted_not_resolved(self):
        obs = [_visual("visual-001", 11000, ["semolina"])]
        [ev] = align_events([_mention("speech-002", 10000, "rice", "chawal", "do mutthi")], obs)["ingredientEvents"]
        assert ev["matchStatus"] == "conflicted"
        assert ev["conflict"] == {"heard": "rice", "seen": ["semolina"]}
        assert ev["canonicalName"] == "rice" and ev["originalExpression"] == "do mutthi"  # nothing silently replaced

    def test_hidden_moment_does_not_create_a_conflict(self):
        obs = [_visual("visual-001", 11000, ["semolina"], occlusion="heavy")]
        events = align_events([_mention("speech-002", 10000, "rice")], obs)["ingredientEvents"]
        assert sorted(e["matchStatus"] for e in events) == ["speech_only", "visual_only"]

    def test_unspoken_addition_is_visually_inferred(self):
        [ev] = align_events([], [_visual("visual-001", 40000, ["cumin"])])["ingredientEvents"]
        assert ev["matchStatus"] == "visual_only" and ev["originalExpression"] is None
        assert "visually inferred" in ev["notes"][0]

    def test_speech_only_when_no_video(self):
        events = align_events([_mention("speech-001", 2000, "oil", "tel", "thoda sa")], [])["ingredientEvents"]
        assert events[0]["matchStatus"] == "speech_only" and events[0]["visual"] is None

    def test_repeat_with_a_different_amount_is_flagged_not_merged(self):
        mentions = [_mention("speech-001", 2000, "salt", "namak", "ek chutki"), _mention("speech-002", 9000, "salt", "namak", "thoda aur")]
        events = align_events(mentions, [])["ingredientEvents"]
        assert len(events) == 2 and events[1]["possibleRepeatOf"] == events[0]["eventId"]

    def test_stirring_is_an_action_not_an_ingredient(self):
        out = align_events([], [_visual("visual-001", 5000, ["rice"], action="stirred")])
        assert out["ingredientEvents"] == [] and out["actions"][0]["action"] == "stirred"

    def test_pinned_pronoun_matches_its_moment(self):
        obs = [_visual("visual-004", 31000, ["cumin"])]
        [ev] = align_events([_mention("speech-004", 30000, "cumin", "Yeh", visual_ref="visual-004")], obs)["ingredientEvents"]
        assert ev["matchStatus"] == "matched"


# ---------------------------------------------------------------- Strands agent (real framework, stubbed Bedrock)


def _converse_reply(mentions):
    return {
        "output": {
            "message": {
                "role": "assistant",
                "content": [{"toolUse": {"toolUseId": "t1", "name": "Mentions", "input": {"mentions": mentions}}}],
            }
        },
        "stopReason": "tool_use",
        "usage": {"inputTokens": 900, "outputTokens": 120, "totalTokens": 1020},
        "metrics": {"latencyMs": 800},
    }


@pytest.fixture
def stub_bedrock(monkeypatch):
    """A real Strands BedrockModel whose boto client is stubbed: requests are validated against the Bedrock API model."""
    model = agent._model()
    stubber = Stubber(model.client)
    monkeypatch.setattr(agent, "_model", lambda: model)
    with stubber:
        yield stubber


class TestStrandsAgent:
    def test_extracts_and_checks_mentions(self, stub_bedrock):
        stub_bedrock.add_response(
            "converse",
            _converse_reply(
                [
                    {"speechEventId": "speech-002", "ingredientWords": "chawal", "quantityWords": "do mutthi", "canonicalName": "rice"},
                    {"speechEventId": "speech-003", "ingredientWords": "namak", "quantityWords": "andaaz se", "canonicalName": "salt"},
                ]
            ),
        )
        out = agent.extract_mentions(TRANSCRIPT, [], {"title": "Khichdi"})
        assert [(m["canonicalName"], m["quantity"]["quantityClass"]) for m in out["mentions"]] == [
            ("rice", "handful"),
            ("salt", "qualitative"),
        ]
        assert out["attempts"] == 1 and out["rejected"] == []
        stub_bedrock.assert_no_pending_responses()

    def test_one_correction_round_when_answers_do_not_check_out(self, stub_bedrock):
        stub_bedrock.add_response(
            "converse", _converse_reply([{"speechEventId": "speech-002", "ingredientWords": "rice", "canonicalName": "rice"}])
        )
        stub_bedrock.add_response(
            "converse", _converse_reply([{"speechEventId": "speech-002", "ingredientWords": "chawal", "canonicalName": "rice"}])
        )
        out = agent.extract_mentions(TRANSCRIPT, [], {})
        assert out["attempts"] == 2 and out["mentions"][0]["spokenName"] == "chawal"

    def test_model_refusal_surfaces(self, stub_bedrock):
        stub_bedrock.add_client_error("converse", "AccessDeniedException", "Operation not allowed")
        with pytest.raises(Exception, match="Operation not allowed"):
            agent.extract_mentions(TRANSCRIPT, [], {})


# ---------------------------------------------------------------- pipeline


def _job_at_generating(call, owner, with_video=True):
    body = {"fileName": "dal.mp4", "mimeType": "video/mp4", "fileSize": 1024, "language": "hi-IN"}
    _, created = call("POST /api/jobs", owner, body)
    job_id = created["jobId"]
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.put_object(Bucket=BUCKET, Key=created["upload"]["fields"]["key"], Body=b"\0" * 1024, ContentType="video/mp4")
    call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": job_id})
    s3.put_object(Bucket=BUCKET, Key=config.transcript_key(job_id), Body=json.dumps({"jobId": job_id, **TRANSCRIPT}))
    attrs = {"transcriptS3Key": config.transcript_key(job_id), "status": "GENERATING_RECIPE"}
    if with_video:
        obs = [_visual("visual-001", 11000, ["rice"]), _visual("visual-002", 21000, ["turmeric"]), _visual("visual-003", 40000, ["cumin"])]
        s3.put_object(Bucket=BUCKET, Key=config.visual_key(job_id), Body=json.dumps({"observations": obs}))
        attrs.update({"visualObservationsS3Key": config.visual_key(job_id), "videoStatus": "DONE"})
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(TABLE)
    table.update_item(
        Key={"PK": f"JOB#{job_id}"},
        UpdateExpression="SET " + ", ".join(f"#k{i} = :v{i}" for i in range(len(attrs))),
        ExpressionAttributeNames={f"#k{i}": k for i, k in enumerate(attrs)},
        ExpressionAttributeValues={f":v{i}": v for i, v in enumerate(attrs.values())},
    )
    return job_id


def _item(job_id):
    return boto3.resource("dynamodb", region_name="us-east-1").Table(TABLE).get_item(Key={"PK": f"JOB#{job_id}"})["Item"]


@pytest.fixture
def fake_extract(monkeypatch):
    holder = {"calls": 0}

    def fake(transcript, observations, job):
        holder["calls"] += 1
        if "error" in holder:
            raise holder["error"]
        raw = Mentions(
            mentions=[
                Mention(speechEventId="speech-001", ingredientWords="tel", quantityWords="thoda sa", canonicalName="oil"),
                Mention(speechEventId="speech-002", ingredientWords="chawal", quantityWords="do mutthi", canonicalName="rice"),
                Mention(speechEventId="speech-003", ingredientWords="Haldi", quantityWords="ek chutki", canonicalName="turmeric"),
                Mention(speechEventId="speech-003", ingredientWords="namak", quantityWords="andaaz se", canonicalName="salt"),
            ]
        )
        valid, errors = validate_mentions(raw, transcript, observations)
        return {"mentions": valid, "rejected": errors, "attempts": 1}

    monkeypatch.setattr(agent, "extract_mentions", fake)
    return holder


@pytest.mark.usefixtures("aws_env")
class TestReconcileStep:
    @pytest.fixture(autouse=True)
    def _stop_after_reconcile(self, monkeypatch):
        monkeypatch.setattr(config, "PIPELINE_LAST_STAGE", "RECONCILE")

    def test_join_hands_off_to_reconcile_once(self, call, owner, continued, monkeypatch):
        from app.jobs import state
        from app.pipeline import join

        job_id = _job_at_generating(call, owner)
        state.transition(job_id, ("GENERATING_RECIPE",), "ANALYSING_VIDEO")
        join.try_advance(job_id)
        join.try_advance(job_id)  # both branches finishing together
        assert continued == [(job_id, "reconcile")]
        assert _item(job_id)["status"] == "GENERATING_RECIPE"

    def test_reconcile_saves_events_and_stops_for_review(self, call, owner, fake_extract):
        job_id = _job_at_generating(call, owner)
        pipeline.lambda_handler({"action": "reconcile", "jobId": job_id}, None)
        pipeline.lambda_handler({"action": "reconcile", "jobId": job_id}, None)  # retry is a no-op
        assert fake_extract["calls"] == 1

        item = _item(job_id)
        assert item["status"] == "NEEDS_REVIEW"
        doc = json.loads(boto3.client("s3", region_name="us-east-1").get_object(Bucket=BUCKET, Key=item["reconciledS3Key"])["Body"].read())
        by_name = {e["canonicalName"]: e for e in doc["ingredientEvents"]}
        assert by_name["rice"]["matchStatus"] == "matched" and by_name["rice"]["originalExpression"] == "do mutthi"
        assert by_name["turmeric"]["matchStatus"] == "matched"
        assert by_name["salt"]["matchStatus"] == "speech_only"
        assert by_name["cumin"]["matchStatus"] == "visual_only"
        assert doc["summary"] == {"ingredients": 5, "matched": 2, "speechOnly": 2, "visualOnly": 1, "conflicted": 0}
        assert "5 ingredients" in item["userFacingError"]
        # The reconciled file never carries a gram value: estimation is Phase 6.
        assert '"g"' not in json.dumps(doc)

    def test_speech_only_job_reconciles_from_words(self, call, owner, fake_extract):
        job_id = _job_at_generating(call, owner, with_video=False)
        pipeline.lambda_handler({"action": "reconcile", "jobId": job_id}, None)
        assert _item(job_id)["ingredientEventCount"] == 4

    def test_unusable_agent_answer_needs_review(self, call, owner, fake_extract):
        fake_extract["error"] = agent.ExtractionFailed("no structured output")
        job_id = _job_at_generating(call, owner)
        pipeline.lambda_handler({"action": "reconcile", "jobId": job_id}, None)
        item = _item(job_id)
        assert item["status"] == "NEEDS_REVIEW" and item["errorCode"] == "REASONING_UNVALIDATED"

    def test_bedrock_error_fails_safely(self, call, owner, fake_extract):
        fake_extract["error"] = RuntimeError("bedrock unavailable")
        job_id = _job_at_generating(call, owner)
        pipeline.lambda_handler({"action": "reconcile", "jobId": job_id}, None)
        item = _item(job_id)
        assert item["status"] == "FAILED" and item["failedStage"] == "GENERATING_RECIPE"
