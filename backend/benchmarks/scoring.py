"""从本地账本生成盲评清单、分组指标和配对结果。"""
import json
import math
import random
from collections import defaultdict
from statistics import mean, median

from app.models.schemas import TripPlan
from app.services.poi_candidates import distance_meters


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    temp.replace(path)


def inspect_plan(payload, req, candidates):
    plan = TripPlan.model_validate(payload)
    ids = [a.poi_id for day in plan.days for a in day.attractions]
    valid = {p["id"] for p in candidates}
    complete = (plan.city == req.city and len(plan.days) == req.travel_days
                and all(day.attractions for day in plan.days)
                and all(key and key in valid for key in ids)
                and len(ids) == len(set(ids)))
    distances = [
        sum(distance_meters(a.location, b.location)
            for a, b in zip(day.attractions, day.attractions[1:]))
        for day in plan.days
    ]
    return dict(complete=complete, selected=ids, daily_counts=[len(d.attractions) for d in plan.days],
                daily_straight_m=distances, duplicate_count=len(ids)-len(set(ids)))


def make_review(rows, cases):
    items = {}
    for row in rows:
        case = cases[row["case_id"]]
        if "evaluation" not in case:
            continue
        for poi in row["candidates"]:
            key = (case["id"], poi["id"])
            items[key] = dict(case_id=case["id"], city=case["city"], request=case["free_text_input"],
                              reference=case["evaluation"], poi=poi, relevance=None,
                              violation=None, invalid=None)
    review = list(items.values())
    random.Random(42).shuffle(review)
    return review


def load_labels(review, expected):
    keys = {(item["case_id"], item["poi"]["id"]) for item in expected}
    labels = {}
    for item in review:
        key = (item["case_id"], item["poi"]["id"])
        if key in labels or key not in keys:
            raise ValueError(f"重复或未知的标注 {key}")
        score = item["relevance"]
        if score is not None and (type(score) is not int or score not in (0, 1, 2)):
            raise ValueError("相关性只能为 0、1、2 或 null")
        for field in ("violation", "invalid"):
            if item[field] is not None and type(item[field]) is not bool:
                raise ValueError(f"{field} 只能为 true、false 或 null")
        labels[key] = item
    if set(labels) != keys:
        raise ValueError("标注清单缺项")
    return labels


def quality(row, labels, negative):
    case = row["case_id"]
    top = row["candidates"][:6]
    metrics = {"categories_at_6": len({p["type"] for p in top if p["type"]})}
    ranked = [labels[case, p["id"]] for p in top]
    if all(item["relevance"] is not None for item in ranked):
        hits = sum(item["relevance"] == 2 for item in ranked)
        metrics.update(precision_at_6=hits / 6, hit_at_6=int(hits > 0))
    if ranked and all(item["invalid"] is not None for item in ranked):
        metrics["invalid_rate"] = mean(int(item["invalid"]) for item in ranked)
    chosen = [labels[case, key] for key in row["selected"]]
    if all(item["relevance"] is not None for item in chosen):
        metrics["plan_hit"] = int(any(item["relevance"] == 2 for item in chosen))
    if negative and chosen and all(item["violation"] is not None for item in chosen):
        metrics["violation_rate"] = int(any(item["violation"] for item in chosen))
    return metrics


def summarize(rows, cases, labels):
    groups = defaultdict(list)
    pairs = defaultdict(dict)
    for row in rows:
        groups[row["variant"]].append(row)
        pairs[row["case_id"], row["round"]][row["variant"]] = row
    report = {}
    for variant, group in groups.items():
        good = [r for r in group if r["complete"]]
        times = sorted(r["elapsed_ms"] for r in good)
        metrics = defaultdict(list)
        for r in group:
            for key in ("input_tokens", "output_tokens", "model_calls", "mcp_calls",
                        "first_stage_ms", "reasoning_tokens", "attraction_count",
                        "hotel_count", "restaurant_count", "breakfast_count", "selected_count",
                        "around_calls", "detail_calls", "text_calls", "weather_calls"):
                if r.get(key) is not None:
                    metrics[key].append(r[key])
            if r["status"] not in ("ok", "degraded"):
                continue
            if r["selected"]:
                metrics["duplicate_rate"].append(r["duplicate_count"]/len(r["selected"]))
            evaluation = cases[r["case_id"]].get("evaluation")
            if evaluation and all((r["case_id"], key) in labels for key in r["selected"]):
                for key, value in quality(r, labels, evaluation["negative_intents"]).items():
                    metrics[key].append(value)
        report[variant] = dict(attempts=len(group), complete=len(good),
            complete_rate=len(good)/len(group),
            degraded_rate=sum(r["status"] == "degraded" for r in group)/len(group),
            errors=sum(r["status"] == "error" for r in group),
            p50_ms=median(times) if times else None,
            p95_ms=times[math.ceil(.95*len(times))-1] if times else None,
            mean={k: {"value": round(mean(v), 5), "n": len(v)} for k,v in metrics.items()})
    if "A" in groups:
        for variant in ("B", "C"):
            deltas = []
            for pair in pairs.values():
                a, other = pair.get("A"), pair.get(variant)
                if not a or not other or not (a["complete"] and other["complete"]):
                    continue
                if a["daily_counts"] == other["daily_counts"] and max(a["daily_counts"]) > 1:
                    deltas.append(sum(other["daily_straight_m"])-sum(a["daily_straight_m"]))
            report[variant]["matched_routes"] = len(deltas)
            report[variant]["median_extra_straight_m_vs_A"] = median(deltas) if deltas else None
        report["B"]["replayed_visit_search"] = True
    if "serial" in groups:
        diffs = [p["serial"]["elapsed_ms"] - p["parallel"]["elapsed_ms"] for p in pairs.values()
                 if all(p.get(k, {}).get("complete") for k in ("serial", "parallel"))]
        a_times = [p["serial"]["elapsed_ms"] for p in pairs.values()
                   if all(p.get(k, {}).get("complete") for k in ("serial", "parallel"))]
        b_times = [a-d for a,d in zip(a_times, diffs)]
        report["paired"] = dict(p50_reduction_pct=round(100*(1-median(b_times)/median(a_times)), 3)
                                if a_times and median(a_times) else None, total=len(pairs), valid=len(diffs),
            faster_fraction=sum(x>0 for x in diffs)/len(diffs) if diffs else None,
            median_saved_ms=median(diffs) if diffs else None)
    return report


def evaluate(folder):
    manifest = json.loads((folder/"manifest.json").read_text(encoding="utf8"))
    rows = [json.loads(line) for line in (folder/"runs.jsonl").read_text(encoding="utf8").splitlines()]
    cases = {c["id"]: c for c in manifest["cases"]}
    expected = make_review(rows, cases)
    path = folder/"review.json"
    if expected and not path.exists():
        write_json(path, expected)
    labels = load_labels(json.loads(path.read_text(encoding="utf8")), expected) if expected else {}
    result = dict(mode=manifest["mode"], experiment=manifest["experiment"], runs=len(rows),
                  expected_runs=manifest["expected_runs"], review_items=len(expected),
                  pending_relevance=sum(i["relevance"] is None for i in labels.values()),
                  groups=summarize(rows, cases, labels))
    write_json(folder/"summary.json", result)
    return result
