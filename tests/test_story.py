"""Tests voor de verhaalregel van het plan."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location(
    "story", Path(__file__).resolve().parent.parent / "custom_components" / "marstek_goedkoop_laden" / "story.py"
)
story = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(story)


class StoryTest(unittest.TestCase):
    def test_waiting_for_charge_shows_saving(self):
        text = story.story_line(
            {"charge_start": "02:00", "charge_avg": 0.29, "charge_kwh": 3.0, "price_now": 0.44}
        )
        self.assertEqual(
            text,
            "Wacht · laden om 02:00 voor € 0,290 (nu € 0,440) · ca. € 0,45 goedkoper dan nu laden",
        )

    def test_small_saving_is_left_out(self):
        text = story.story_line(
            {"charge_start": "02:00", "charge_avg": 0.29, "charge_kwh": 0.01, "price_now": 0.30}
        )
        self.assertNotIn("goedkoper", text)

    def test_charging_now(self):
        text = story.story_line(
            {"charging": True, "charge_power_w": 1900, "price_now": 0.29, "charge_end": "05:00"}
        )
        self.assertEqual(text, "Laadt 1900 W · € 0,290 · klaar om 05:00")

    def test_hold_has_reason_and_end(self):
        text = story.story_line({"hold": True, "hold_until": "14:00", "hold_reason": "reden"})
        self.assertEqual(text, "Houdt vast tot 14:00 · reden")

    def test_selling_and_negative_come_first(self):
        self.assertTrue(story.story_line({"selling": True, "hold": True}).startswith("Verkoopt"))
        self.assertTrue(story.story_line({"negative": True, "selling": True}).startswith("Laadt op vol"))

    def test_falls_back_to_plan_text(self):
        self.assertEqual(story.story_line({"text": "Geen bijladen"}), "Geen bijladen")


if __name__ == "__main__":
    unittest.main()
