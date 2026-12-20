"""Fix-pack regression tests (2026-12-20), Items 4a/4c.

Two settled catches ride on these:

- Border-lot stats labeling (556 Simsbury Rd check, 2026-10-18):
  when a packet's town statistics anchor on a different town than
  the parcel's (stats_town != town), the borrowing is disclosed in
  words — in screen.json (nearby_wells.stats_town_note) and in the
  snapshot's provenance card. Same-town packets carry no note.

- Coordinate provenance detail (183 Chamberlain publish-fix brief,
  2026-10-17): a geocode result may carry a free-text source_detail
  (e.g. a Census point cross-checked against listing coordinates);
  screen.json's coordinates block passes it through instead of
  dropping it, so the shipped packet's provenance says where the
  pin actually came from.

Run: python3 -m unittest test_fix_pack_2026_12_20 -v  (from fulfillment/)
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, ".")
from pipeline import nearby_wells as NW  # noqa: E402
from pipeline import screen  # noqa: E402


def _order():
    return {"order_id": "ORD-TEST-FIXPACK", "tier": "free",
            "property_address": "556 Simsbury Rd, Bloomfield, CT 06002",
            "parcel_acres": 1.0,
            "customer": {"name": "Test User", "email": "t@example.com",
                         "phone": ""}}


def _wells(town="Bloomfield", stats_town="Simsbury"):
    return {
        "source": "CT DCP Socrata wphv-ux6v (test fixture)",
        "total_water_supply_wells": 3,
        "wells_with_depth_yield": 3,
        "depth_count": 3, "yield_count": 3, "paired_count": 3,
        "zero_yield_count": 0, "missing_yield_count": 0,
        "missing_depth_count": 0, "records_in_radius": 3,
        "abandonment_records_in_radius": 0,
        "town_water_supply_count": 5, "town_abandonment_count": 0,
        "radius_m": 3000,
        "depth_ft": {"min": 200.0, "median": 400.0, "max": 623.0},
        "yield_gpm": {"min": 5.0, "median": 10.0, "max": 30.0},
        "town": town, "stats_town": stats_town,
        "town_stats_fallback": stats_town != town,
        "town_depth_ft": {"p90": 583.0, "median": 523.0, "n": 5,
                          "water_supply_n": 5, "abandonment_n": 0},
        "wells": [],
    }


def _wq():
    return {"flags": [], "source": "test", "final_word": ""}


def _setbacks():
    return {"items": []}


def _geo(**kw):
    g = {"lat": 41.8381823, "lon": -72.784415, "source": "nominatim",
         "display_name": "556, Simsbury Road, Bloomfield, CT"}
    g.update(kw)
    return g


class TestStatsTownNote(unittest.TestCase):
    def test_borrowed_stats_town_is_labeled(self):
        note = NW.stats_town_note(_wells())
        self.assertIsNotNone(note)
        self.assertIn("Simsbury", note)
        self.assertIn("Bloomfield", note)
        self.assertIn("not Bloomfield", note)

    def test_own_stats_town_needs_no_note(self):
        self.assertIsNone(
            NW.stats_town_note(_wells(town="Windsor", stats_town="Windsor")))

    def test_missing_towns_no_note(self):
        self.assertIsNone(NW.stats_town_note({}))
        self.assertIsNone(NW.stats_town_note({"town": "Bloomfield"}))


class TestScreenCarriesTheLabel(unittest.TestCase):
    def test_screen_json_note_present_on_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            path = screen.build_screen_json(
                _order(), _geo(), _wells(), _wq(), _setbacks(), d)
            doc = json.load(open(path))
        note = doc["nearby_wells"]["stats_town_note"]
        self.assertIn("Simsbury", note)
        self.assertIn("Bloomfield", note)
        self.assertEqual(doc["nearby_wells"]["town"], "Bloomfield")
        self.assertEqual(doc["nearby_wells"]["stats_town"], "Simsbury")

    def test_screen_json_note_null_when_own_town(self):
        with tempfile.TemporaryDirectory() as d:
            path = screen.build_screen_json(
                _order(), _geo(), _wells("Windsor", "Windsor"),
                _wq(), _setbacks(), d)
            doc = json.load(open(path))
        self.assertIsNone(doc["nearby_wells"]["stats_town_note"])

    def test_screen_html_provenance_card_discloses_borrowing(self):
        with tempfile.TemporaryDirectory() as d:
            path = screen.build_screen(
                _order(), _geo(), _wells(), _wq(), _setbacks(), d)
            html = open(path).read()
        self.assertIn("Town statistics below are Simsbury", html)

    def test_screen_html_no_note_when_own_town(self):
        with tempfile.TemporaryDirectory() as d:
            path = screen.build_screen(
                _order(), _geo(), _wells("Windsor", "Windsor"),
                _wq(), _setbacks(), d)
            html = open(path).read()
        self.assertNotIn("Town statistics below are", html)


class TestCoordinateSourceDetail(unittest.TestCase):
    def test_source_detail_passes_through(self):
        detail = ("US Census geocoder point; cross-checked against "
                  "listing coordinates 41.9006, -72.5235")
        with tempfile.TemporaryDirectory() as d:
            path = screen.build_screen_json(
                _order(), _geo(source="order_supplied",
                               source_detail=detail),
                _wells(), _wq(), _setbacks(), d)
            doc = json.load(open(path))
        self.assertEqual(doc["coordinates"]["source_detail"], detail)
        self.assertEqual(doc["coordinates"]["source"], "order_supplied")

    def test_source_detail_null_when_absent(self):
        with tempfile.TemporaryDirectory() as d:
            path = screen.build_screen_json(
                _order(), _geo(), _wells(), _wq(), _setbacks(), d)
            doc = json.load(open(path))
        self.assertIsNone(doc["coordinates"]["source_detail"])


if __name__ == "__main__":
    unittest.main()
