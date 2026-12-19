import unittest
from datetime import date

from benchmarks.run import request_for, schedule, variants
from benchmarks.scoring import load_labels, make_review, quality, summarize


class BenchmarkTests(unittest.TestCase):
    def test_balanced_performance_schedule(self):
        plan = list(schedule("performance", range(12), 3))
        self.assertEqual(len(plan), 36)
        for repeat in (1, 2, 3):
            orders = [o for r, _, o in plan if r == repeat]
            self.assertEqual(orders.count(["serial", "parallel"]), 6)
            self.assertEqual(orders.count(["parallel", "serial"]), 6)
        for case in range(12):
            a, b, c = [o for _, k, o in plan if k == case]
            self.assertEqual(a, b[::-1])
            self.assertEqual(a, c)

    def test_matched_triples_exclude_missing_and_incomplete(self):
        from benchmarks.governance_report import ARMS, compare
        rows = [dict(case_id=i, variant=k, round=1, complete=i != 2, elapsed_ms=1200,
                     status="degraded" if i == 1 else "ok")
                for i in range(4) for k in ARMS][:-1]
        report = compare(rows)
        self.assertEqual(report["all_attempts"]["n"], 11)
        self.assertEqual(report["matched"]["managed"]["n"], 2)
        self.assertEqual(report["non_degraded"]["split"]["n"], 1)
        rows[0]["diagnostics"] = [{"code": "budget", "tool": "denied"}]
        self.assertEqual(compare(rows)["matched"]["managed"]["n"], 1)

    def test_governance_orders(self):
        orders = [tuple(order) for _, _, order in schedule("governance", range(6), 1)]
        self.assertEqual(len(set(orders)), 6)
        for variant in ("baseline", "managed", "split"):
            self.assertEqual(sum(order[0] == variant for order in orders), 2)
        self.assertEqual(variants("smoke", 0, 1), ["split"])

    def test_dates_and_label_isolation(self):
        case = dict(id="example", city="广州", travel_days=2, start_offset_days=1,
                    transportation="步行", accommodation="民宿", free_text_input="老街",
                    evaluation={"secret": "only_for_review"})
        request = request_for(case, date(2026, 12, 30))
        self.assertEqual((request.start_date, request.end_date), ("2026-12-31", "2027-01-01"))
        self.assertNotIn("only_for_review", request.model_dump_json())
        self.assertEqual(request.free_text_input, "老街")
        self.assertEqual(variants("performance", 0, 1), variants("performance", 0, 2)[::-1])

    def test_blind_scoring_and_missing_labels(self):
        candidates = [{"id": "a", "type": "住宅"}, {"id": "b", "type": "市场"}]
        row = dict(case_id="example", candidates=candidates, selected=["b"], variant="A")
        cases = {"example": dict(id="example", city="广州", free_text_input="市集", evaluation={})}
        review = make_review([row, dict(row, variant="C")], cases)
        self.assertEqual(len(review), 2)
        self.assertTrue(all("variant" not in r for r in review))
        labels = load_labels(review, review)
        self.assertNotIn("plan_hit", quality(row, labels, True))
        for item in review:
            relevant = item["poi"]["id"] == "b"
            item.update(relevance=2 if relevant else 1, violation=not relevant, invalid=not relevant)
        metrics = quality(row, labels, True)
        self.assertEqual(metrics, dict(categories_at_6=2, precision_at_6=1/6, hit_at_6=1,
                                       invalid_rate=.5, plan_hit=1, violation_rate=0))
        self.assertNotIn("violation_rate", quality(row, labels, False))
        with self.assertRaises(ValueError):
            load_labels(review + review, review)
        review[0]["relevance"] = 3
        with self.assertRaises(ValueError):
            load_labels(review, review)

    def test_failed_pairs_do_not_improve_latency(self):
        base = dict(case_id="p", round=1, complete=True, selected=[], status="ok")
        rows = [dict(base, variant="serial", elapsed_ms=100),
                dict(base, variant="parallel", elapsed_ms=60),
                dict(base, variant="serial", round=2, elapsed_ms=200),
                dict(base, variant="parallel", round=2, elapsed_ms=1, status="error", complete=False)]
        report = summarize(rows, {"p": {}}, {})
        self.assertEqual(report["parallel"]["complete_rate"], .5)
        self.assertEqual(report["paired"]["valid"], 1)
        self.assertEqual(report["paired"]["p50_reduction_pct"], 40)
