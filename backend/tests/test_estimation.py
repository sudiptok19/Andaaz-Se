"""Phase 6: calibration parsing, the quantity estimator, the honesty schema and the pipeline step."""

import json

import boto3
import pytest
from pydantic import ValidationError

from app.estimation.calibration import find_calibration, parse_calibrations
from app.estimation.estimator import estimate_quantity, round_range
from app.estimation.schema import IngredientQuantity
from app.estimation.service import estimate_all
from app.reasoning.align import align_events
from app.reasoning.quantity_phrase import classify_quantity


def _event(canonical, spoken, quantity, excerpt=None, visual=None, start=10_000):
    """A realistic reconciled event, built by the real align step."""
    excerpt = excerpt or f"{quantity or ''} {spoken} daal do".strip()
    mention = {
        "speechEventId": "speech-001",
        "startMs": start,
        "endMs": start + 2000,
        "excerpt": excerpt,
        "spokenName": spoken,
        "canonicalName": canonical,
        "canonicalSource": "lexicon",
        "quantity": classify_quantity(quantity),
        "visualRef": None,
    }
    [event] = align_events([mention], visual or [])["ingredientEvents"]
    return event


def _obs(candidates, cue=None, start=10_500, occlusion="none"):
    return {
        "observationId": "visual-001",
        "timestampMs": start,
        "endMs": start + 2000,
        "ingredientCandidates": candidates,
        "action": "added_to_pot",
        "actionDescription": "added to the pot",
        "visibleQuantityCue": cue,
        "occlusion": occlusion,
        "limitations": [],
    }


def _est(event, context=None):
    item = estimate_quantity(event, parse_calibrations(context))
    IngredientQuantity(ingredientId="ing_1", **item)  # every result must pass the honesty schema
    return item


# ---------------------------------------------------------------- calibration


class TestCalibration:
    def test_katori_in_ml(self):
        [c] = parse_calibrations("Serves four. The steel katori holds 150 ml.")
        assert c["unit"] == "katori" and c["perUnit"] == (150, 150) and c["approximate"] is False

    def test_approximate_cup_widens_the_range(self):
        [c] = parse_calibrations("The katori holds about one cup")
        assert c["approximate"] is True and c["via"] == "cup"
        assert c["perUnit"][0] == pytest.approx(236.6 * 0.9) and c["perUnit"][1] == pytest.approx(250 * 1.1)

    def test_handful_for_one_ingredient(self):
        [c] = parse_calibrations("Dida's mutthi is roughly half a cup of rice")
        assert c["unit"] == "handful" and c["ingredient"] == "rice"
        assert find_calibration([c], "handful", "basmati rice") is c
        assert find_calibration([c], "handful", "lentils") is None  # a rice handful says nothing about dal

    def test_equals_sign(self):
        [c] = parse_calibrations("Our glass = 200 ml")
        assert c["unit"] == "glass" and c["perUnit"] == (200, 200)

    def test_weight_needs_an_ingredient(self):
        assert parse_calibrations("A mutthi is 100 g") == []
        [c] = parse_calibrations("A mutthi of rice is 100 g")
        assert c["kind"] == "mass" and c["ingredient"] == "rice"

    def test_unrelated_notes_are_ignored(self):
        assert parse_calibrations("Serves four. Dida is from Kolkata. Use a heavy kadhai.") == []


# ---------------------------------------------------------------- estimator (playbook §13 test cases)


class TestEstimator:
    def test_clear_spoken_standard_quantity(self):
        item = _est(_event("chicken", "chicken", "aadha kilo", "Aadha kilo chicken hai"))
        assert (item["quantityStatus"], item["minQuantity"], item["maxQuantity"], item["unit"]) == ("stated", 500, 500, "g")
        assert item["confidence"] == "high" and item["originalExpression"] == "Aadha kilo chicken"

    def test_two_handfuls_of_rice_keeps_the_phrase(self):
        item = _est(_event("rice", "chawal", "do mutthi", "Ab do mutthi chawal daal do"))
        assert item["quantityStatus"] == "not_estimated" and item["minQuantity"] is None and item["unit"] is None
        assert item["originalExpression"] == "do mutthi chawal"
        assert "handful" in item["userFacingNote"]

    def test_handful_is_estimated_only_from_the_family_calibration(self):
        event = _event("rice", "chawal", "do mutthi", "Ab do mutthi chawal daal do")
        item = _est(event, "Dida's mutthi is roughly half a cup of rice")
        assert item["quantityStatus"] == "estimated" and item["method"] == "family_calibration"
        assert item["unit"] == "ml"  # no verified density for rice, so no grams
        assert item["confidence"] == "low"  # approximate, and via a cup of unknown size
        assert item["minQuantity"] <= 2 * 0.5 * 236.6 * 0.9 and item["maxQuantity"] >= 2 * 0.5 * 250 * 1.1
        assert any("family's note" in a for a in item["assumptions"])

    def test_calibrated_katori_with_density_gives_grams(self):
        event = _event("refined flour", "maida", "do katori", "Do katori maida lo")
        item = _est(event, "The steel katori holds 150 ml.")
        assert item["quantityStatus"] == "estimated" and item["unit"] == "g" and item["confidence"] == "medium"
        assert item["method"] == "family_calibration_plus_density"
        # 300 ml x (0.43..0.58 g/ml), rounded outward
        assert item["minQuantity"] <= 300 * 0.43 and item["maxQuantity"] >= 300 * 0.58
        assert any("King Arthur" in a for a in item["assumptions"])

    def test_salt_to_taste(self):
        item = _est(_event("salt", "namak", "andaaz se", "namak andaaz se"))
        assert item["quantityStatus"] == "not_estimated" and item["minQuantity"] is None
        assert "to taste" in item["userFacingNote"]

    def test_thoda_sa_is_never_converted(self):
        item = _est(_event("oil", "tel", "thoda sa", "thoda sa tel garam karo"), "The steel katori holds 150 ml.")
        assert item["quantityStatus"] == "not_estimated"

    def test_unknown_household_utensil_is_not_estimated(self):
        item = _est(_event("wheat flour", "atta", "do katori", "do katori atta"))
        assert item["quantityStatus"] == "not_estimated" and "katori" in item["userFacingNote"]

    def test_ingredient_hidden_by_hand_gets_no_estimate(self):
        event = _event(
            "rice", "chawal", None, "chawal daal do", visual=[_obs(["rice"], "a heap partly hidden by a hand", occlusion="heavy")]
        )
        item = _est(event)
        assert item["quantityStatus"] == "not_estimated" and item["minQuantity"] is None
        assert any("can't weigh" in a for a in item["assumptions"])

    def test_speech_video_disagreement_is_conflicted(self):
        event = _event("rice", "chawal", "do mutthi", "do mutthi chawal", visual=[_obs(["semolina"])])
        item = _est(event)
        assert item["quantityStatus"] == "conflicted" and item["reviewRequired"] is True
        assert item["displayName"] == "Rice or semolina?" and item["minQuantity"] is None

    def test_video_only_has_no_amount(self):
        [event] = align_events([], [_obs(["cumin"], "a small spoonful")])["ingredientEvents"]
        item = _est(event)
        assert item["quantityStatus"] == "not_estimated" and item["originalExpression"] is None

    def test_spoken_count_is_stated(self):
        item = _est(_event("onion", "pyaaz", "do", "do pyaaz kaat lo"))
        assert (item["quantityStatus"], item["minQuantity"], item["unit"]) == ("stated", 2, "onions")
        tomato = _est(_event("tomato", "tamatar", "teen", "teen tamatar"))
        assert tomato["unit"] == "tomatoes"

    def test_teaspoon_is_stated_but_not_high_confidence(self):
        item = _est(_event("turmeric", "haldi", "aadha chammach", "aadha chammach haldi"))
        assert item["quantityStatus"] == "not_estimated"  # an everyday spoon is a household utensil
        tsp = _est(_event("turmeric", "haldi", "1 tsp", "1 tsp haldi"))
        assert (tsp["quantityStatus"], tsp["unit"], tsp["confidence"]) == ("stated", "tsp", "medium")

    def test_measuring_cup_of_water_gives_a_range(self):
        item = _est(_event("water", "pani", "do measuring cup", "do measuring cup pani"))
        assert item["quantityStatus"] == "estimated" and item["unit"] == "g" and item["confidence"] == "medium"
        assert item["minQuantity"] <= 2 * 236.6 * 0.99 and item["maxQuantity"] >= 2 * 250

    def test_video_count_that_disagrees_is_flagged(self):
        event = _event("rice", "chawal", "do mutthi", "do mutthi chawal", visual=[_obs(["rice"], "three hand transfers")])
        item = _est(event, "Dida's mutthi is 120 ml of rice")
        assert item["reviewRequired"] is True and item["confidence"] == "low"
        assert any("video seems to show 3" in a for a in item["assumptions"])

    def test_litre_is_stated_in_ml(self):
        item = _est(_event("milk", "doodh", "aadha litre", "aadha litre doodh"))
        assert (item["minQuantity"], item["unit"], item["method"]) == (500, "ml", "stated_standard_measure")


class TestRounding:
    @pytest.mark.parametrize(
        "lo, hi, expected",
        [(17.43, 19.2, (17, 20)), (129.0, 174.0, (120, 180)), (0.43, 0.87, (0.4, 0.9)), (2.2, 2.2, (2, 3)), (2475, 2750, (2450, 2750))],
    )
    def test_rounds_outward_without_false_precision(self, lo, hi, expected):
        assert round_range(lo, hi) == expected


# ---------------------------------------------------------------- honesty schema


def _valid(**over):
    base = {
        "ingredientId": "ing_1",
        "canonicalName": "rice",
        "displayName": "Rice",
        "originalExpression": "do mutthi chawal",
        "quantityStatus": "estimated",
        "minQuantity": 200,
        "maxQuantity": 260,
        "unit": "ml",
        "confidence": "low",
        "method": "family_calibration",
        "quantityClass": "handful",
        "evidenceRefs": [{"type": "speech", "ref": "speech-001", "startMs": 0, "excerpt": "do mutthi chawal"}],
        "assumptions": ["based on the family's note"],
        "reviewRequired": False,
        "startMs": 0,
        "endMs": 1000,
        "matchStatus": "speech_only",
    }
    base.update(over)
    return base


class TestSchema:
    def test_valid(self):
        IngredientQuantity(**_valid())

    @pytest.mark.parametrize(
        "over, message",
        [
            ({"method": "visual_volume_plus_density"}, "only estimated from the family's own calibration"),
            ({"confidence": "high"}, "never high confidence"),
            ({"quantityStatus": "not_estimated"}, "must not carry an amount"),
            ({"minQuantity": 300}, "min <= max"),
            ({"unit": "cups"}, "g or ml"),
            ({"assumptions": []}, "explain its assumptions"),
            ({"matchStatus": "visual_only"}, "seen only on video"),
            ({"quantityClass": "qualitative", "method": "household_utensil_hint"}, "family's own calibration"),
        ],
    )
    def test_rejects_dishonest_results(self, over, message):
        with pytest.raises(ValidationError, match=message):
            IngredientQuantity(**_valid(**over))


# ---------------------------------------------------------------- pipeline


@pytest.mark.usefixtures("aws_env")
class TestEstimateStep:
    @pytest.fixture(autouse=True)
    def _stop_after_estimates(self, monkeypatch):
        from app import config

        monkeypatch.setattr(config, "PIPELINE_LAST_STAGE", "ESTIMATE")

    def test_reconcile_then_estimate(self, call, owner, fake_extract_with_context):
        from app.pipeline import handler as pipeline

        job_id = fake_extract_with_context("Dida's mutthi is about half a cup of rice.")
        pipeline.lambda_handler({"action": "reconcile", "jobId": job_id}, None)

        table = boto3.resource("dynamodb", region_name="us-east-1").Table("andaaz-test")
        item = table.get_item(Key={"PK": f"JOB#{job_id}"})["Item"]
        assert item["status"] == "NEEDS_REVIEW"
        assert "1 estimated" in item["userFacingError"] and "kept as spoken" in item["userFacingError"]
        body = boto3.client("s3", region_name="us-east-1").get_object(Bucket="andaaz-test-videos", Key=item["estimatesS3Key"])["Body"]
        estimates = json.loads(body.read())
        by_name = {i["canonicalName"]: i for i in estimates["ingredients"]}
        assert by_name["rice"]["quantityStatus"] == "estimated" and by_name["rice"]["unit"] == "ml"
        assert by_name["salt"]["quantityStatus"] == "not_estimated"
        assert by_name["turmeric"]["quantityStatus"] == "not_estimated"  # "ek chutki" with no calibration
        assert by_name["cumin"]["matchStatus"] == "visual_only" and by_name["cumin"]["minQuantity"] is None
        assert [i["ingredientId"] for i in estimates["ingredients"]] == [f"ing_{n}" for n in range(1, 6)]

    def test_estimate_all_validates_every_item(self):
        job = {"jobId": "job_x", "context": None}
        reconciled = {"ingredientEvents": [_event("salt", "namak", "thoda", "thoda namak")]}
        out = estimate_all(job, reconciled)
        assert out["ingredients"][0]["quantityStatus"] == "not_estimated" and out["reviewRequired"] is False


@pytest.fixture
def fake_extract_with_context(call, owner, monkeypatch):
    """Reuses the Phase 5 pipeline fixtures with a family note on the job."""
    from app.reasoning import agent
    from app.reasoning.agent import Mention, Mentions, validate_mentions
    from tests.test_reasoning import _job_at_generating

    def fake(transcript, observations, job):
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

    def make(context: str) -> str:
        job_id = _job_at_generating(call, owner)
        boto3.resource("dynamodb", region_name="us-east-1").Table("andaaz-test").update_item(
            Key={"PK": f"JOB#{job_id}"}, UpdateExpression="SET context = :c", ExpressionAttributeValues={":c": context}
        )
        return job_id

    return make
