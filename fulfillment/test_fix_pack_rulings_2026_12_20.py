"""Fix-pack rulings regression tests (2026-12-20).

Two owner rulings closed the fix pack's open exceptions:

- Chamberlain cost (Item A): the deep end says BOTH numbers. The
  "If it fights you" scenario prices a smoothed depth (the town
  p90); when the town stats carry the deepest single well actually
  on record beyond that anchor, the band carries it as
  observed_deepest at the same high-end rate, and the cost section
  leads with both figures and explains which is which. Packets
  whose stored town stats predate the max field render exactly
  as before.

- Walnut entitlement rule (Item B): audience is no longer set by
  acreage alone. An order may carry a structured entitlement
  signal (closed vocabulary, assembled where the order is put
  together); "single_residence_only" overrides the acreage
  default at both audience sites (snapshot JSON + verdict
  framing) and the override is stamped into screen.json for
  audit. Evidence text on the order is never read by verdict
  code: the pipeline contains no reference to it at all, which
  the grep test below pins.

Run: python3 -m unittest test_fix_pack_rulings_2026_12_20 -v
"""
import glob
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, ".")
from pipeline import report  # noqa: E402
from pipeline import screen  # noqa: E402

ENT = {"signal": "single_residence_only", "source": "listing",
       "detail": "Agricultural zoning: one single-family residence"}


def _order(**kw):
    o = {"order_id": "ORD-TEST-RULINGS", "tier": "free",
         "property_address": "0 Walnut Dr, Windsor, CT 06095",
         "parcel_acres": 13.3,
         "customer": {"name": "Test User", "email": "t@example.com",
                      "phone": ""}}
    o.update(kw)
    return o


def _wells(**kw):
    w = {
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
        "town": "Windsor", "stats_town": "Windsor",
        "town_stats_fallback": False,
        "town_depth_ft": {"p90": 583.0, "median": 523.0, "n": 5,
                          "water_supply_n": 5, "abandonment_n": 0},
        "wells": [],
    }
    w.update(kw)
    return w


def _wq():
    return {"flags": [], "source": "test", "final_word": ""}


def _setbacks():
    return {"items": []}


def _geo():
    return {"lat": 41.85, "lon": -72.66, "source": "nominatim",
            "display_name": "Walnut Drive, Windsor, CT"}


def _screen_json(order, wells):
    with tempfile.TemporaryDirectory() as d:
        path = screen.build_screen_json(order, _geo(), wells,
                                        _wq(), _setbacks(), d)
        return json.load(open(path))


class TestEntitlementOverride(unittest.TestCase):
    def test_a_signal_overrides_acreage(self):
        # (a) 13.3-acre order + single_residence_only -> single_family
        doc = _screen_json(_order(entitlement=ENT), _wells())
        self.assertEqual(doc["audience"], "single_family")
        self.assertEqual(doc["parcel_acres"], 13.3)
        stamp = doc["entitlement_override"]
        self.assertEqual(stamp["signal"], "single_residence_only")
        self.assertEqual(stamp["source"], "listing")
        self.assertEqual(stamp["audience_without_override"],
                         "developer_tract")
        self.assertEqual(stamp["audience"], "single_family")
        # Verdict framing is the single-family form too: identical
        # to the same wells judged with no acreage at all.
        cls, word, _note = report._verdict(_wells(), 13.3, ENT)
        cls0, word0, _n0 = report._verdict(_wells(), None)
        self.assertEqual((cls, word), (cls0, word0))

    def test_b_no_signal_acreage_rule_unchanged(self):
        # (b) 18-acre order, no entitlement field -> developer_tract
        doc = _screen_json(_order(parcel_acres=18.0), _wells())
        self.assertEqual(doc["audience"], "developer_tract")
        self.assertNotIn("entitlement_override", doc)
        _cls, word, _note = report._verdict(_wells(), 18.0)
        self.assertIn("tract", word)

    def test_c_non_overriding_signal_keeps_tract(self):
        # (c) signal present but not an overriding value -> tract stays
        ent = {"signal": "multi_residence", "source": "listing",
               "detail": "Subdivision approved for multiple homes"}
        doc = _screen_json(_order(parcel_acres=18.0, entitlement=ent),
                           _wells())
        self.assertEqual(doc["audience"], "developer_tract")
        self.assertNotIn("entitlement_override", doc)
        _cls, word, _note = report._verdict(_wells(), 18.0, ent)
        self.assertIn("tract", word)

    def test_report_html_honors_override(self):
        # build_report has its own verdict call site: pin it, so the
        # full report cannot quietly keep the tract frame while the
        # snapshot moves on (this exact miss was caught in review).
        wells = _wells(total_water_supply_wells=0,
                       wells_with_depth_yield=0, depth_count=0,
                       yield_count=0, paired_count=0,
                       records_in_radius=5,
                       abandonment_records_in_radius=5,
                       town_water_supply_count=0,
                       town_abandonment_count=47,
                       depth_ft={"min": None, "median": None,
                                 "max": None},
                       yield_gpm={"min": None, "median": None,
                                  "max": None})
        with tempfile.TemporaryDirectory() as d:
            path = report.build_report(_order(entitlement=ENT),
                                       _geo(), wells, _wq(),
                                       _setbacks(), {"drillers": []}, d)
            html = open(path).read()
        self.assertNotIn("At tract scale", html)
        self.assertNotIn("lot by lot", html)
        with tempfile.TemporaryDirectory() as d:
            path = report.build_report(_order(), _geo(), wells, _wq(),
                                       _setbacks(), {"drillers": []}, d)
            html = open(path).read()
        self.assertIn("At tract scale", html)

    def test_public_water_branch_honors_override(self):
        # The Walnut path itself: abandonment-heavy record on a big
        # parcel. Without a signal the verdict leads with the tract
        # form (lots, lot by lot); with the signal it must not.
        wells = _wells(total_water_supply_wells=0,
                       wells_with_depth_yield=0, depth_count=0,
                       yield_count=0, paired_count=0,
                       records_in_radius=5,
                       abandonment_records_in_radius=5,
                       town_water_supply_count=0,
                       town_abandonment_count=47,
                       depth_ft={"min": None, "median": None,
                                 "max": None},
                       yield_gpm={"min": None, "median": None,
                                  "max": None})
        _c, _w, tract_note = report._verdict(wells, 13.3)
        self.assertIn("lot by lot", tract_note)
        cls, word, note = report._verdict(wells, 13.3, ENT)
        self.assertEqual(cls, "caution")
        self.assertEqual(
            word, "Wells here were sealed: check for a street main "
                  "before budgeting")
        self.assertNotIn("lot by lot", note)
        self.assertNotIn("At tract scale", note)


class TestEvidenceTextNeverRead(unittest.TestCase):
    def test_pipeline_has_no_reference_to_evidence_field(self):
        # The order's evidence text is carried as data only. No
        # pipeline module may reference it: verdict code reads the
        # structured signal, never the prose.
        here = os.path.dirname(os.path.abspath(__file__))
        offenders = []
        for path in glob.glob(os.path.join(here, "pipeline", "*.py")):
            with open(path) as f:
                if "listing_copy" in f.read():
                    offenders.append(os.path.basename(path))
        self.assertEqual(offenders, [])

    def test_evidence_text_does_not_move_the_verdict(self):
        # Prose full of developer language changes nothing, in
        # either direction: acreage and the signal decide.
        prose = ("Subdivision lots for sale: developer tract, "
                 "multiple residences, paper roads planned")
        doc = _screen_json(_order(parcel_acres=18.0,
                                  listing_copy=prose), _wells())
        self.assertEqual(doc["audience"], "developer_tract")
        doc = _screen_json(_order(parcel_acres=1.0,
                                  listing_copy=prose), _wells())
        self.assertEqual(doc["audience"], "single_family")
        doc = _screen_json(_order(entitlement=ENT,
                                  listing_copy=prose), _wells())
        self.assertEqual(doc["audience"], "single_family")


def _cost_wells(with_max=True):
    td = {"p90": 463.0, "median": 245.0, "n": 9,
          "water_supply_n": 9, "abandonment_n": 0}
    if with_max:
        td["max"] = 623.0
    return _wells(
        town="East Windsor", stats_town="East Windsor",
        depth_ft={"min": 140.0, "median": 200.0, "max": 350.0},
        town_depth_ft=td)


class TestObservedDeepest(unittest.TestCase):
    def test_band_carries_both_figures(self):
        band = report.cost_band(_cost_wells())
        deep = band["scenarios"][2]
        self.assertEqual(deep["depth_ft"], 463.0)
        self.assertEqual(deep["estimate_usd"], 30095)
        obs = band["observed_deepest"]
        self.assertEqual(obs["depth_ft"], 623.0)
        self.assertEqual(obs["rate_usd_per_ft"],
                         deep["rate_usd_per_ft"])
        self.assertEqual(obs["estimate_usd"], 40495)

    def test_section_leads_with_both_and_explains(self):
        html = report._cost_section(_cost_wells())
        self.assertIn("Budget about $30,095; the deepest well on "
                      "record nearby would run about $40,495.", html)
        self.assertIn("463 ft", html)
        self.assertIn("623 ft", html)
        self.assertIn("smoothed", html)

    def test_no_max_no_observed_deepest(self):
        band = report.cost_band(_cost_wells(with_max=False))
        self.assertNotIn("observed_deepest", band)
        html = report._cost_section(_cost_wells(with_max=False))
        self.assertNotIn("deepest well on record nearby", html)
        self.assertIn("$30,095", html)

    def test_max_below_anchor_no_observed_deepest(self):
        wells = _cost_wells()
        wells["town_depth_ft"]["max"] = 400.0
        band = report.cost_band(wells)
        self.assertNotIn("observed_deepest", band)


if __name__ == "__main__":
    unittest.main()
