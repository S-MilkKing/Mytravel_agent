"""只读复核第五阶段本地账本，打印同用例三组对照和所有尝试的消耗。"""
import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import median

ARMS = ("baseline", "managed", "split")


def metrics(rows):
    def total(field):
        if any(x.get(field) is None for x in rows):
            return None
        return sum(x[field] for x in rows)

    times = [x["elapsed_ms"] for x in rows if x["complete"]]
    events = [e for x in rows for e in x.get("diagnostics", [])]
    return dict(n=len(rows), complete=len(times), status=dict(Counter(x["status"] for x in rows)),
                p50_s=round(median(times)/1000, 3) if times else None,
                amap=total("amap_calls"), mcp=total("mcp_calls"), details=total("detail_calls"),
                models=total("model_calls"), inputs=total("input_tokens"), outputs=total("output_tokens"),
                cache_hits=sum(e["tool"] == "cache_hit" for e in events),
                failures=dict(Counter(e["code"] for e in events if e.get("code") not in (None, "ok"))))


def compare(rows):
    triples = defaultdict(dict)
    for row in rows:
        group = triples[row["case_id"], row["round"]]
        if row["variant"] in group:
            raise ValueError("重复的实验组记录")
        group[row["variant"]] = row
    valid = [g for g in triples.values()
             if all(g.get(k, {}).get("complete") for k in ARMS)
             and not any(e.get("code") == "budget" for r in g.values()
                         for e in r.get("diagnostics", []))]
    clean = [g for g in valid if all(g[k]["status"] == "ok" for k in ARMS)]

    def summarize(groups):
        return {k: metrics([g[k] for g in groups]) for k in ARMS}

    return dict(all_attempts=metrics(rows), matched=summarize(valid), non_degraded=summarize(clean))


def audit(folder):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    if manifest["experiment"] != "governance":
        raise ValueError("仅支持 governance")
    rows = [json.loads(s) for s in (folder / "runs.jsonl").read_text(encoding="utf8").splitlines()]
    order = [(r["case_id"], r["round"], variant, i) for r in manifest["schedule"]
             for i, variant in enumerate(r["order"], 1)]
    if [(r["case_id"], r["round"], r["variant"], r["position"]) for r in rows] != order[:len(rows)]:
        raise ValueError("账本与计划顺序不符")
    for r in rows:
        if r["run_id"] != manifest["run_id"] or r["batch_used"] > manifest["budget"]:
            raise ValueError("批次或预算不符")
        if "decision_sha256" in r:
            data = (folder / (r["trace_id"] + ".decision.json")).read_bytes()
            if sha256(data).hexdigest() != r["decision_sha256"]:
                raise ValueError("候选快照已改变")
        if "diagnostics" in r:
            web = sum(x["tool"] in ("web_detail", "web_other") for x in r["diagnostics"])
            if r["amap_calls"] != r["mcp_calls"] + web:
                raise ValueError("工具计数不一致")
    return dict(expected=len(order), recorded=len(rows), **compare(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(audit(parser.parse_args().folder), ensure_ascii=False, indent=2))
