"""
`align_events` (playbook §4.4, §6): merges speech mentions and visual observations into
ingredient-addition events, deterministically.

1. Adjacent visual observations of the same action on the same ingredient become one visual
   event, so one long pour is not counted as several additions.
2. A speech mention matches a visual event when the ingredient agrees and the times are close.
   Several mentions matched to the same visual event are one addition ("chawal daalo ...
   haan, chawal daal diya").
3. A mention with no match but an unexplained visual addition right next to it, showing a
   different known ingredient, is CONFLICTED: both stay visible and nothing is chosen.
4. A repeated mention with no visual support merges into the earlier one only when it adds
   no new quantity information and is close in time; otherwise it stays separate and is
   flagged as a possible repeat.
5. Visual additions nobody spoke about are kept as visually inferred.
"""

from typing import Any

from app.reasoning import lexicon

ADDITION_ACTIONS = {"added_to_pot", "poured", "measured"}
GROUP_GAP_MS = 3_000  # visual observations closer than this, same action + ingredient, are one event
MATCH_BEFORE_MS = 15_000  # cooks often name the ingredient a little before adding it ...
MATCH_AFTER_MS = 20_000  # ... or comment while / after adding it
CONFLICT_WINDOW_MS = 8_000
REPEAT_WINDOW_MS = 30_000
OCCLUSION_RANK = {"none": 0, "partial": 1, "heavy": 2}


def group_visual(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for obs in sorted(observations, key=lambda o: o["timestampMs"]):
        candidates = [lexicon.canonical_for_seen(c) for c in obs.get("ingredientCandidates", []) if c]
        candidates = list(dict.fromkeys(c for c in candidates if c))
        last = groups[-1] if groups else None
        if (
            last is not None
            and last["action"] == obs["action"]
            and obs["timestampMs"] - last["endMs"] <= GROUP_GAP_MS
            and (
                (not candidates and not last["candidates"])
                or any(lexicon.same_ingredient(a, b) for a in candidates for b in last["candidates"])
            )
        ):
            last["observationRefs"].append(obs["observationId"])
            last["endMs"] = max(last["endMs"], obs.get("endMs", obs["timestampMs"]))
            last["candidates"] += [c for c in candidates if c not in last["candidates"]]
            last["descriptions"].append(obs["actionDescription"])
            if obs.get("visibleQuantityCue"):
                last["quantityCues"].append(obs["visibleQuantityCue"])
            if OCCLUSION_RANK.get(obs.get("occlusion"), 1) > OCCLUSION_RANK[last["occlusion"]]:
                last["occlusion"] = obs["occlusion"]
            last["limitations"] += [x for x in obs.get("limitations", []) if x not in last["limitations"]]
            continue
        groups.append(
            {
                "observationRefs": [obs["observationId"]],
                "startMs": obs["timestampMs"],
                "endMs": obs.get("endMs", obs["timestampMs"]),
                "action": obs["action"],
                "candidates": candidates,
                "descriptions": [obs["actionDescription"]],
                "quantityCues": [obs["visibleQuantityCue"]] if obs.get("visibleQuantityCue") else [],
                "occlusion": obs.get("occlusion", "partial"),
                "limitations": list(obs.get("limitations", [])),
                "isAddition": obs["action"] in ADDITION_ACTIONS,
            }
        )
    for i, g in enumerate(groups, start=1):
        g["visualEventId"] = f"vevent-{i:03d}"
    return groups


def _gap(mention: dict[str, Any], group: dict[str, Any]) -> int:
    """How far the visual event is from the allowed window around the mention (0 = inside)."""
    lo, hi = mention["startMs"] - MATCH_BEFORE_MS, mention["endMs"] + MATCH_AFTER_MS
    if group["endMs"] < lo:
        return lo - group["endMs"]
    if group["startMs"] > hi:
        return group["startMs"] - hi
    return 0


def _distance(mention: dict[str, Any], group: dict[str, Any]) -> int:
    if group["endMs"] < mention["startMs"]:
        return mention["startMs"] - group["endMs"]
    if group["startMs"] > mention["endMs"]:
        return group["startMs"] - mention["endMs"]
    return 0


def _speech_ref(m: dict[str, Any]) -> dict[str, Any]:
    return {"type": "speech", "ref": m["speechEventId"], "startMs": m["startMs"], "excerpt": m["excerpt"]}


def _video_refs(g: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"type": "video", "ref": ref, "startMs": g["startMs"], "excerpt": g["descriptions"][min(i, len(g["descriptions"]) - 1)]}
        for i, ref in enumerate(g["observationRefs"])
    ]


def _visual_summary(g: dict[str, Any]) -> dict[str, Any]:
    return {
        "visualEventId": g["visualEventId"],
        "candidates": g["candidates"],
        "quantityCues": g["quantityCues"],
        "occlusion": g["occlusion"],
        "limitations": g["limitations"],
    }


def align_events(mentions: list[dict[str, Any]], observations: list[dict[str, Any]]) -> dict[str, Any]:
    """
    mentions: validated speech mentions, each with speechEventId, startMs, endMs, excerpt,
              canonicalName, spokenName, quantity (from classify_quantity), visualRef (optional).
    Returns {"ingredientEvents": [...], "actions": [...], "visualEvents": [...]}.
    """
    groups = group_visual(observations)
    additions = [g for g in groups if g["isAddition"]]
    obs_to_group = {ref: g for g in groups for ref in g["observationRefs"]}
    mentions = sorted(mentions, key=lambda m: m["startMs"])

    # --- 1. match mentions to visual additions (ingredient agrees, time close; closest wins)
    match: dict[int, dict[str, Any]] = {}
    for idx, m in enumerate(mentions):
        pinned = obs_to_group.get(m.get("visualRef") or "")
        if pinned is not None and pinned["isAddition"]:
            match[idx] = pinned  # the model resolved "yeh" / "this" to a specific moment
            continue
        options = [g for g in additions if _gap(m, g) == 0 and any(lexicon.same_ingredient(m["canonicalName"], c) for c in g["candidates"])]
        if options:
            match[idx] = min(options, key=lambda g: _distance(m, g))

    events: list[dict[str, Any]] = []
    by_group: dict[str, dict[str, Any]] = {}

    def new_event(m: dict[str, Any] | None, status: str, group: dict[str, Any] | None) -> dict[str, Any]:
        ev: dict[str, Any] = {
            "canonicalName": m["canonicalName"] if m else (group["candidates"][0] if group and group["candidates"] else "unknown"),
            "canonicalSource": m.get("canonicalSource", "lexicon") if m else "video",
            "spokenNames": [m["spokenName"]] if m else [],
            "originalExpression": (m["quantity"]["phrase"] if m else None),
            "quantity": m["quantity"] if m else None,
            "matchStatus": status,
            "startMs": min(x for x in [m["startMs"] if m else None, group["startMs"] if group else None] if x is not None),
            "endMs": max(x for x in [m["endMs"] if m else None, group["endMs"] if group else None] if x is not None),
            "evidenceRefs": ([_speech_ref(m)] if m else []) + (_video_refs(group) if group else []),
            "visual": _visual_summary(group) if group else None,
            "mergedMentions": 1 if m else 0,
            "notes": [],
        }
        events.append(ev)
        return ev

    def add_mention(ev: dict[str, Any], m: dict[str, Any], note: str) -> None:
        ev["evidenceRefs"].insert(sum(1 for r in ev["evidenceRefs"] if r["type"] == "speech"), _speech_ref(m))
        if m["spokenName"] not in ev["spokenNames"]:
            ev["spokenNames"].append(m["spokenName"])
        ev["mergedMentions"] += 1
        ev["startMs"], ev["endMs"] = min(ev["startMs"], m["startMs"]), max(ev["endMs"], m["endMs"])
        if m["quantity"]["phrase"]:
            if not ev["originalExpression"]:
                ev["originalExpression"], ev["quantity"] = m["quantity"]["phrase"], m["quantity"]
            elif m["quantity"]["phrase"].casefold() != ev["originalExpression"].casefold():
                ev["notes"].append(f"the cook also said “{m['quantity']['phrase']}” for this addition")
        if note not in ev["notes"]:
            ev["notes"].append(note)

    # --- 2. matched mentions: one event per visual addition
    unmatched: list[dict[str, Any]] = []
    for idx, m in enumerate(mentions):
        g = match.get(idx)
        if g is None:
            unmatched.append(m)
            continue
        if g["visualEventId"] in by_group:
            add_mention(by_group[g["visualEventId"]], m, "mentioned more than once; counted as one addition")
        else:
            by_group[g["visualEventId"]] = new_event(m, "matched", g)

    # --- 3. unmatched mentions: conflict, repeat, or speech-only
    used = set(by_group)
    for m in unmatched:
        near = [
            g
            for g in additions
            if g["visualEventId"] not in used and _distance(m, g) <= CONFLICT_WINDOW_MS and g["occlusion"] != "heavy" and g["candidates"]
        ]
        disagreeing = [
            g
            for g in near
            if lexicon.is_known(g["candidates"][0])
            and lexicon.is_known(m["canonicalName"])
            and not any(lexicon.same_ingredient(m["canonicalName"], c) for c in g["candidates"])
        ]
        if disagreeing:
            g = min(disagreeing, key=lambda g: _distance(m, g))
            used.add(g["visualEventId"])
            ev = new_event(m, "conflicted", g)
            ev["conflict"] = {"heard": m["canonicalName"], "seen": g["candidates"]}
            ev["notes"].append(f"the cook said {m['canonicalName']} but the video looks like {' or '.join(g['candidates'])}; please check")
            continue

        earlier = next(
            (
                e
                for e in reversed(events)
                if e["matchStatus"] in ("matched", "speech_only")
                and lexicon.same_ingredient(e["canonicalName"], m["canonicalName"])
                and 0 <= m["startMs"] - e["endMs"] <= REPEAT_WINDOW_MS
            ),
            None,
        )
        adds_new_amount = (
            bool(m["quantity"]["phrase"])
            and bool(earlier and earlier["originalExpression"])
            and (m["quantity"]["phrase"].casefold() != (earlier["originalExpression"] or "").casefold())
        )
        if earlier is not None and not adds_new_amount:
            add_mention(earlier, m, "mentioned again shortly after; counted as one addition")
            continue
        ev = new_event(m, "speech_only", None)
        if earlier is not None:
            ev["possibleRepeatOf"] = earlier
            ev["notes"].append("the same ingredient was mentioned shortly before with a different amount; it may be the same addition")

    # --- 4. visual additions nobody mentioned
    for g in additions:
        if g["visualEventId"] in used:
            continue
        ev = new_event(None, "visual_only", g)
        ev["notes"].append("seen in the video but not mentioned by the cook (visually inferred)")

    # --- 5. order, number, and replace object links with ids
    events.sort(key=lambda e: e["startMs"])
    for i, ev in enumerate(events, start=1):
        ev["eventId"] = f"ing-{i:03d}"
    for ev in events:
        if "possibleRepeatOf" in ev:
            ev["possibleRepeatOf"] = ev["possibleRepeatOf"]["eventId"]
    ordered = [{"eventId": ev.pop("eventId"), **ev} for ev in events]

    actions = [
        {
            "visualEventId": g["visualEventId"],
            "action": g["action"],
            "startMs": g["startMs"],
            "endMs": g["endMs"],
            "candidates": g["candidates"],
            "description": g["descriptions"][0],
            "observationRefs": g["observationRefs"],
        }
        for g in groups
        if not g["isAddition"]
    ]
    return {"ingredientEvents": ordered, "actions": actions, "visualEventCount": len(groups)}
