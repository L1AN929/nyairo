import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from components.life.scripts import proactive_outreach_producer as producer
from components.phone import outbound_outbox_view as outbox
from components.phone import v02_runtime_migration_view as settings
from components.world.scripts import v03_economy_illness_bridge as ecology
from scripts import nyairo_day


BOOT = "2026-11-20T08:00:00+08:00"
NOW = "2026-11-20T09:15:00+08:00"


class ProactiveSettings(unittest.TestCase):
    def setUp(self):
        for target in ("socket.connect", "socket.connect_ex", "getaddrinfo", "create_connection"):
            blocked = patch(f"socket.{target}", side_effect=AssertionError("network disabled"))
            self.addCleanup(blocked.stop)
            blocked.start()
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        nyairo_day.bootstrap_living_foundation_state(self.root, now_iso=BOOT)
        spark_file = self.root / "life/v05_inner_spark.json"
        spark = json.loads(spark_file.read_text(encoding="utf-8"))
        spark["sleep_wake_state"].update({
            "phase": "just_woke",
            "last_dream_roll_date": "2026-11-20",
            "morning_dream": {
                "dream_id": "synthetic-1", "date_key": "2026-11-20", "vivid": True,
                "fades_after_hour": 12, "fragment_cn": "梦见街角书店挂着一串铜风铃。",
                "source_echoes": ["bookshop"],
            },
        })
        spark_file.write_text(json.dumps(spark), encoding="utf-8")

    def configure(self, **fields):
        status, response = settings.mutate_v02_runtime_migration_view(
            self.root, {"action": "configure_proactive_outbound", **fields},
            actor_side="partner", now_iso=NOW,
        )
        self.assertEqual(status, 200, response)
        self.assertTrue(response["ok"])

    def tick(self, now=NOW):
        return producer.evaluate_heartbeat_outreach_triggers(self.root, now_iso=now)

    def pending(self, now=NOW):
        status, view = outbox.read_outbound_pending_view(self.root, now_iso=now)
        self.assertEqual(status, 200)
        return view["data"]

    def claim(self, item, now=NOW):
        return outbox.handle_outbound_ack_action(
            self.root, {"action": "claim", "item_kind": item["item_kind"],
                        "item_id": item["item_id"], "operation_key": f"claim-{item['item_id']}"},
            now_iso=now,
        )

    def test_pause_resume_live_producer_pending_and_claim(self):
        self.configure(enabled=False)
        self.assertEqual(self.tick()["reason_code"], "PROACTIVE_DISABLED")
        self.assertEqual(self.pending()["items"], [])
        self.configure(enabled=True)
        self.assertEqual(self.tick()["enqueued_count"], 1)
        item, = self.pending()["items"]
        self.assertTrue(item["deliverable_now"])
        self.configure(enabled=False)
        self.assertEqual(self.tick()["enqueued_count"], 0)
        held, = self.pending()["items"]
        self.assertEqual((held["item_id"], held["text"]), (item["item_id"], item["text"]))
        self.assertFalse(held["deliverable_now"])
        self.assertFalse(held["quiet_hours_held"])
        status, response = self.claim(item)
        self.assertEqual((status, response["reason_code"]), (409, "PROACTIVE_DISABLED"))
        receipt = ecology.apply_v03_ecology_command(
            self.root, {"action": "send_contextual_reply", "reply_kind": "explicit_user_reminder",
                        "text": "合成的用户提醒。"}, actor_side="subject", now_iso=NOW,
        )["receipt"]
        self.assertFalse(receipt["consumes_proactive_quota"])
        self.configure(enabled=True)
        retained, = self.pending()["items"]
        self.assertEqual(retained["text"], item["text"])
        self.assertTrue(retained["deliverable_now"])
        expired_at = "2026-11-20T21:15:00+08:00"
        self.assertEqual(self.pending(expired_at)["items"], [])
        status, response = self.claim(item, expired_at)
        self.assertEqual((status, response["reason_code"]), (409, "OUTBOUND_EXPIRED"))
        status, response = self.claim(item)
        self.assertEqual(status, 200, response)
        self.assertEqual(self.tick()["reason_code"], "OUTBOUND_INTERVAL_TOO_SOON")

    def test_quiet_hours_apply_to_production_pending_and_claim(self):
        self.configure(enabled=True, quiet_start_hm="08:00", quiet_end_hm="10:00")
        for now in ("2026-11-20T08:00:00+08:00", "2026-11-20T01:59:59Z"):
            self.assertEqual(self.tick(now)["reason_code"], "QUIET_HOURS_ACTIVE")
            self.assertTrue(self.pending(now)["quiet_hours_active"])
        end = "2026-11-20T10:00:00+08:00"
        self.assertEqual(self.tick(end)["enqueued_count"], 1)
        item, = self.pending(end)["items"]
        self.assertTrue(item["deliverable_now"])
        self.configure(quiet_start_hm="10:00", quiet_end_hm="08:00")
        self.assertTrue(self.pending(end)["items"][0]["quiet_hours_held"])
        status, response = self.claim(item, end)
        self.assertEqual((status, response["reason_code"]), (409, "QUIET_HOURS_ACTIVE"))
        self.configure(quiet_end_hm="10:00")
        self.assertFalse(self.pending(end)["quiet_hours_active"])
        status, response = self.claim(item, end)
        self.assertEqual(status, 200, response)

    def test_legacy_ecology_and_previously_saved_preferences(self):
        # A legacy character has ecology and no F-113 settings section.
        runtime = self.root / "phone/v02_runtime_migration.json"
        runtime.write_text(json.dumps({"mode_config": {"mode": "NORMAL"}}), encoding="utf-8")
        ecology.apply_v03_ecology_command(
            self.root, {"action": "configure_outbound_quota", "quiet_start_hhmm": "08:00",
                        "quiet_end_hhmm": "10:00"}, actor_side="partner", now_iso=BOOT,
        )
        self.assertEqual(self.tick()["reason_code"], "QUIET_HOURS_ACTIVE")
        self.assertEqual(self.tick("2026-11-20T10:00:00+08:00")["enqueued_count"], 1)
        # A settings change must supersede the older ecology window without rebuilding ecology.
        self.configure(enabled=True, quiet_start_hm="11:00", quiet_end_hm="12:00")
        self.assertFalse(self.pending()["quiet_hours_active"])
        self.assertTrue(self.pending("2026-11-20T11:00:00+08:00")["quiet_hours_active"])
        # A later explicit ecology edit still works, including a one-sided change.
        ecology.apply_v03_ecology_command(
            self.root, {"action": "configure_outbound_quota", "quiet_start_hhmm": "09:00"},
            actor_side="partner", now_iso=NOW,
        )
        self.assertTrue(self.pending()["quiet_hours_active"])
        self.assertFalse(self.pending("2026-11-20T12:00:00+08:00")["quiet_hours_active"])

    def test_existing_mismatched_settings_work_without_resave(self):
        # The released schema could save F-113 hours while ecology kept its defaults.
        runtime = self.root / "phone/v02_runtime_migration.json"
        runtime.write_text(json.dumps({"proactive_outbound": {
            "enabled": True, "quiet_start_hm": "08:00", "quiet_end_hm": "10:00",
        }}), encoding="utf-8")
        self.assertEqual(self.tick()["reason_code"], "QUIET_HOURS_ACTIVE")
        self.assertTrue(self.pending()["quiet_hours_active"])


if __name__ == "__main__":
    unittest.main()
