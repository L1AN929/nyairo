#!/usr/bin/env python3
"""One real stop on her own walk leaves one concrete on-site note (0.2 / Ch.27).

The staged walk already proves which stop was actually reached on which trip.  This
test adds only the missing experience proof: at that stop she may save a concrete note;
re-reading the route later names the exact trip and stop it came from, without turning
a sentence into a photo, without writing for an unreached stop, and without letting a
later trip overwrite the first note.

What this proves, against the real owners:

* a note can be saved only at the stop the persisted progress says she is standing at,
  in the current ``journey_seq``; before departure / at an unwalked stop / with a stale
  journey identity it is refused and nothing is written;
* no note appears by itself after an arrival ("到了也可什么不记");
* the note keeps the then-fact ``reached_at`` and the save time, never today's weather;
* a reached but unmapped stop is not linked to the place booklet ("地图不对应就不给联动");
* a firsthand place-booklet entry recorded during this trip is reused read-only; an
  entry from an earlier trip is not misattributed to this one;
* the same stop on a re-walked trip leaves a second note, and the first is untouched;
* notes are text (``kind == "text"``) and a route's real album photo stays a separate
  route-level fact, never claimed by the text;
* the private text never reaches the partner projection;
* adding a note does not duplicate the route's existing walk option.

Run:  /root/nya-venv/bin/python -B -m unittest tests.test_observation_from_one_walk -v
"""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "world" / "service" / "bridge"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "components" / "native" / "integration"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.phone import outing_places_view as outing_view  # noqa: E402
from components.phone import place_booklet_readonly_adapter as booklet  # noqa: E402
from components.phone import walk_observation_view as obs_view  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from tests.test_follow_saved_walk_in_stages import (  # noqa: E402
    ROUTE_STOPS,
    T0,
    _SavedWalkBase,
)

T1 = "2026-11-15T09:15:00+08:00"
T2 = "2026-11-15T09:30:00+08:00"
T3 = "2026-11-15T09:45:00+08:00"
T_DAY2 = "2026-11-16T09:00:00+08:00"
T_BEFORE = "2026-11-14T08:00:00+08:00"

NOTE_A = "坡道街角的窗台积着一层薄灰，午前的光走得很慢。"
NOTE_B = "旧书店临街的那张小桌比想象中安静，翻页声都听得见。"
NOTE_C = "河边的长椅背面刻着别人的名字，风把水面吹出一层细皱。"
NOTE_D = "又走到坡道街角，这次闻到了刚出炉的面包。"

BOOKLET_TEXT = "窗边的木桌有点旧，午后光落在桌角，安静得能听见笔尖。"


class _ObservationBase(_SavedWalkBase):
    def walk_to(self, route_id: str, source_ref: str, decision_id: str, now_iso: str) -> dict:
        event = self.event_for(
            self.collect(now_iso=now_iso), source_ref, decision_id=decision_id
        )
        result = self.settle(event, now_iso=now_iso)
        self.assertEqual(result["status"], "APPLIED", result)
        return result

    def record(
        self,
        route_id: str,
        *,
        journey_seq: int,
        stop_index: int,
        place_id: str,
        text: str | None,
        operation_key: str,
        now_iso: str,
    ) -> dict:
        return obs_view.record_walk_observation_from_walk(
            self.root,
            route_id=route_id,
            journey_seq=journey_seq,
            stop_index=stop_index,
            place_id=place_id,
            text=text,
            operation_key=operation_key,
            now_iso=now_iso,
        )

    def routes_block(self, *, subject_view: bool, album_readability=None) -> dict:
        state, reason = outing_view.read_routes_market_state(self.root)
        self.assertIsNone(reason)
        places = outing_view.classify_world_places([
            {"place_id": place_id, "name": f"地点{index}", "kind": "shop"}
            for index, place_id in enumerate(ROUTE_STOPS)
        ])
        return outing_view.routes_market_block(
            state=state,
            state_reason=None,
            world_places=places,
            world_available=True,
            world_reason=None,
            album_readability=dict(album_readability or {}),
            wallet={
                "wallet_status": "unavailable",
                "reason_code": outing_view.GENESIS_NOT_INITIALIZED,
            },
            local_date="2026-11-15",
            subject_view=subject_view,
        )

    def observations(self, route_id: str) -> list[dict]:
        return list(self.route_state(route_id).get("observations") or [])


class ReachedStopNoteTest(_ObservationBase):
    def test_01_one_reached_stop_leaves_a_text_note_with_trip_and_stop(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_to(route_id, f"route:{route_id}", "walk-1", T0)
        walk = self.route_state(route_id)["walk_state"]
        self.assertEqual(walk["status"], outing_view.WALK_STAGE_AT_STOP)
        self.assertEqual(walk["journey_seq"], 0)

        result = self.record(
            route_id,
            journey_seq=0,
            stop_index=0,
            place_id=ROUTE_STOPS[0],
            text=NOTE_A,
            operation_key="note-1",
            now_iso=T1,
        )
        self.assertEqual(result["status"], "APPLIED", result)
        note = result["observation"]
        self.assertEqual(note["kind"], "text")
        self.assertEqual(note["source"], "text")
        self.assertEqual(note["text"], NOTE_A)
        self.assertEqual(note["journey_seq"], 0)
        self.assertEqual(note["stop_index"], 0)
        self.assertEqual(note["place_id"], ROUTE_STOPS[0])
        # The then-fact is the arrival time; the save time is later.  No current
        # weather is stored as if it had been observed at the stop.
        self.assertEqual(note["reached_at"], walk["last_reached_at"])
        self.assertEqual(note["recorded_at"], T1)
        self.assertNotIn("weather", note)

        persisted = self.observations(route_id)
        self.assertEqual(len(persisted), 1)

        # Same operation key is a replay, even with different text: no second entry.
        replay = self.record(
            route_id,
            journey_seq=0,
            stop_index=0,
            place_id=ROUTE_STOPS[0],
            text="不该出现的第二段文字",
            operation_key="note-1",
            now_iso=T2,
        )
        self.assertEqual(replay["status"], "UNCHANGED", replay)
        self.assertEqual(replay["observation"]["text"], NOTE_A)
        self.assertEqual(len(self.observations(route_id)), 1)

        subject = self.routes_block(subject_view=True)["routes"][0]
        self.assertEqual(subject["photo_status"], "none")
        self.assertEqual(len(subject["observations"]), 1)
        shown = subject["observations"][0]
        self.assertEqual(
            (shown["journey_seq"], shown["stop_index"], shown["place_id"]),
            (0, 0, ROUTE_STOPS[0]),
        )
        self.assertEqual(shown["text"], NOTE_A)
        self.assertEqual(shown["reached_at"], walk["last_reached_at"])

        partner = self.routes_block(subject_view=False)["routes"][0]
        self.assertNotIn("observations", partner)
        self.assertNotIn(NOTE_A, json.dumps(partner, ensure_ascii=False))

        # Saving a note never duplicates the route's existing ordinary option.
        refs = [
            desc.get("source_ref")
            for desc in self.collect(now_iso=T1)["descriptors"].values()
        ]
        self.assertEqual(refs.count(f"route:{route_id}:stage:1"), 1)
        self.assertNotIn(f"route:{route_id}:note:0", refs)


class UnreachedStopTest(_ObservationBase):
    def test_02_no_note_without_an_actual_arrival(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]

        # Before departure nothing was reached, so no note can exist or be written.
        with self.assertRaises(obs_view.WalkObservationRefused) as before:
            self.record(route_id, journey_seq=0, stop_index=0,
                        place_id=ROUTE_STOPS[0], text=NOTE_A,
                        operation_key="early", now_iso=T0)
        self.assertEqual(before.exception.reason_code, "WALK_OBSERVATION_STOP_NOT_REACHED")
        self.assertEqual(self.observations(route_id), [])

        # Arriving at the first stop does not write a note by itself.
        self.walk_to(route_id, f"route:{route_id}", "walk-1", T0)
        self.assertEqual(self.observations(route_id), [])

        # The next stop was not walked yet; no "she saw it then" record may be made.
        with self.assertRaises(obs_view.WalkObservationRefused) as unreached:
            self.record(route_id, journey_seq=0, stop_index=1,
                        place_id=ROUTE_STOPS[1], text=NOTE_B,
                        operation_key="skip-ahead", now_iso=T1)
        self.assertEqual(unreached.exception.reason_code, "WALK_OBSERVATION_STOP_NOT_REACHED")

        # A note from the previous trip's identity cannot be attached to this progress.
        with self.assertRaises(obs_view.WalkObservationRefused) as stale:
            self.record(route_id, journey_seq=1, stop_index=0,
                        place_id=ROUTE_STOPS[0], text=NOTE_A,
                        operation_key="stale", now_iso=T1)
        self.assertEqual(stale.exception.reason_code, "WALK_OBSERVATION_STALE_JOURNEY")
        self.assertEqual(self.observations(route_id), [])

    def test_03_a_stop_without_a_canonical_map_is_not_linked(self) -> None:
        state = outing_view.empty_routes_market_state()
        state, route, _changed = outing_view.apply_save_walk_route(
            state,
            title="没有正式对应地点的路线",
            place_ids=["beach_hut_xyz"],
            valid_place_ids={"beach_hut_xyz"},
            now_iso=T0,
        )
        route_id = route["route_id"]
        state, _row, _changed = outing_view.apply_record_saved_walk_stage(
            state,
            route_id=route_id,
            status=outing_view.WALK_STAGE_AT_STOP,
            reached_stop_index=0,
            reached_place_ids=["beach_hut_xyz"],
            now_iso=T0,
        )
        outing_view.write_routes_market_state(self.root, state)

        self.assertIsNone(booklet.walk_stop_correspondence("beach_hut_xyz"))
        self.assertEqual(
            booklet.walk_stop_correspondence("street_1")["v04_place_id"],
            "street_corner",
        )
        with self.assertRaises(obs_view.WalkObservationRefused) as refused:
            self.record(route_id, journey_seq=0, stop_index=0,
                        place_id="beach_hut_xyz", text=NOTE_A,
                        operation_key="unmapped", now_iso=T1)
        self.assertEqual(refused.exception.reason_code, "WALK_OBSERVATION_MAP_UNPROVEN")
        self.assertEqual(self.observations(route_id), [])


class SecondTripSameStopTest(_ObservationBase):
    def test_04_a_rewalked_stop_adds_a_second_note_without_overwriting_the_first(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]

        self.walk_to(route_id, f"route:{route_id}", "d1-first", T0)
        self.record(route_id, journey_seq=0, stop_index=0, place_id=ROUTE_STOPS[0],
                    text=NOTE_A, operation_key="d1-note-0", now_iso=T1)
        self.walk_to(route_id, f"route:{route_id}:stage:1", "d1-stage-1", T1)
        self.record(route_id, journey_seq=0, stop_index=1, place_id=ROUTE_STOPS[1],
                    text=NOTE_B, operation_key="d1-note-1", now_iso=T2)
        self.walk_to(route_id, f"route:{route_id}:stage:2", "d1-stage-2", T2)
        self.record(route_id, journey_seq=0, stop_index=2, place_id=ROUTE_STOPS[2],
                    text=NOTE_C, operation_key="d1-note-2", now_iso=T3)

        first_trip = self.observations(route_id)
        self.assertEqual([row["text"] for row in first_trip], [NOTE_A, NOTE_B, NOTE_C])
        self.assertEqual([row["journey_seq"] for row in first_trip], [0, 0, 0])
        self.assertEqual(self.route_state(route_id)["walk_state"]["status"], "completed")

        # The next day she explicitly re-walks the same saved route (not a copy).
        self.walk_to(route_id, f"route:{route_id}:rewalk", "d2-rewalk", T_DAY2)
        walk = self.route_state(route_id)["walk_state"]
        self.assertEqual(walk["journey_seq"], 1)
        self.assertEqual(walk["status"], outing_view.WALK_STAGE_AT_STOP)

        result = self.record(route_id, journey_seq=1, stop_index=0,
                             place_id=ROUTE_STOPS[0], text=NOTE_D,
                             operation_key="d2-note-0", now_iso=T_DAY2)
        self.assertEqual(result["status"], "APPLIED", result)

        notes = self.observations(route_id)
        self.assertEqual([row["text"] for row in notes], [NOTE_A, NOTE_B, NOTE_C, NOTE_D])
        self.assertEqual([row["journey_seq"] for row in notes], [0, 0, 0, 1])
        self.assertEqual([row["stop_index"] for row in notes], [0, 1, 2, 0])
        self.assertEqual(notes[0]["text"], NOTE_A)  # first trip's note untouched

        shown = self.routes_block(subject_view=True)["routes"][0]["observations"]
        self.assertEqual(
            [(row["journey_seq"], row["stop_index"]) for row in shown],
            [(0, 0), (0, 1), (0, 2), (1, 0)],
        )
        self.assertNotIn(NOTE_A, json.dumps(
            self.routes_block(subject_view=False), ensure_ascii=False
        ))


class PlaceBookletReuseTest(_ObservationBase):
    def _seed_booklet(self, impression: str, recorded_at: str) -> Path:
        state = v04.default_state()
        state["places"]["street_corner"]["knowledge_status"] = "visited"
        state["public_life"]["place_booklet"]["entries"]["street_corner"] = {
            "place_id": "street_corner",
            "place_name": state["places"]["street_corner"]["name"],
            "quietness_band": "quiet",
            "impression": impression,
            "next_step_hint": None,
            "recorded_at": recorded_at,
        }
        v04.save_state_atomic(self.root, state)
        return self.root / "world" / "v04_neighborhood_state.json"

    def test_05_booklet_entry_from_this_trip_is_reused_read_only(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_to(route_id, f"route:{route_id}", "walk-1", T0)

        # An entry from an earlier day is not this trip's observation.
        self._seed_booklet("之前那趟记下的安静，不该算到这一趟。", T_BEFORE)
        with self.assertRaises(obs_view.WalkObservationRefused) as old:
            self.record(route_id, journey_seq=0, stop_index=0,
                        place_id=ROUTE_STOPS[0], text=None,
                        operation_key="booklet-old", now_iso=T1)
        self.assertEqual(old.exception.reason_code, "WALK_OBSERVATION_TEXT_REQUIRED")
        self.assertEqual(self.observations(route_id), [])

        # A firsthand entry recorded during this trip is reused as text, not rewritten.
        path = self._seed_booklet(BOOKLET_TEXT, T1)
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        result = self.record(route_id, journey_seq=0, stop_index=0,
                             place_id=ROUTE_STOPS[0], text=None,
                             operation_key="booklet-now", now_iso=T2)
        self.assertEqual(result["status"], "APPLIED", result)
        note = result["observation"]
        self.assertEqual(note["source"], "place_booklet")
        self.assertEqual(note["text"], BOOKLET_TEXT)
        self.assertEqual(note["kind"], "text")
        self.assertEqual(note["reached_at"], T0)
        self.assertEqual(note["recorded_at"], T2)
        # The world booklet is untouched by the read-only linkage.
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)


class TextIsNotAPhotoTest(_ObservationBase):
    def test_06_text_note_stays_text_while_a_real_photo_stays_route_level(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        state, _reason = outing_view.read_routes_market_state(self.root)
        state, _route, changed = outing_view.apply_save_walk_route(
            state,
            route_id=route_id,
            title=route["title"],
            place_ids=list(ROUTE_STOPS),
            valid_place_ids=set(ROUTE_STOPS),
            album_artifact_id="album_real_001",
            album_supplied=True,
            shared=True,
            now_iso=T0,
        )
        self.assertTrue(changed)
        outing_view.write_routes_market_state(self.root, state)
        self.walk_to(route_id, f"route:{route_id}", "walk-1", T0)

        result = self.record(route_id, journey_seq=0, stop_index=0,
                             place_id=ROUTE_STOPS[0], text=NOTE_A,
                             operation_key="text-not-photo", now_iso=T1)
        note = result["observation"]
        self.assertEqual(note["kind"], "text")
        self.assertNotIn("photo_artifact_id", note)
        self.assertNotIn("album_artifact_id", note)

        subject = self.routes_block(
            subject_view=True, album_readability={"album_real_001": True}
        )["routes"][0]
        self.assertEqual(subject["photo_status"], "available")
        self.assertEqual(subject["album_artifact_id"], "album_real_001")
        self.assertEqual(subject["observations"][0]["kind"], "text")

        partner = self.routes_block(
            subject_view=False, album_readability={"album_real_001": True}
        )["routes"][0]
        self.assertEqual(partner["photo_status"], "available")
        self.assertNotIn("album_real_001", json.dumps(partner, ensure_ascii=False))
        self.assertNotIn(NOTE_A, json.dumps(partner, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
