"""Run controlled prompt comparison experiments in chat-lab.
Usage:
  SF_API_KEY=... python3 chat-lab/run_exp.py --model Qwen/Qwen3-8B --exp round1
"""
import argparse
import json
import os
import random
import time

from metrics import summarize
from prompts import STRATEGIES
from provider import OpenAICompatProvider, clean_script_reply

HERE = os.path.dirname(os.path.abspath(__file__))


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def render_compare_md(exp_id, model, strategies, items, results, stats):
    by_key = {(r["id"], r["strategy"]): r for r in results}
    lines = [
        f"# chat-lab 实验对比：{exp_id}",
        f"- 模型：`{model}`（`enable_thinking=False`）",
        f"- 策略：{', '.join(strategies)}",
        "",
        "## 汇总指标",
        "",
        "| 策略 | 条数 | 错误 | 中位字数 | >60字占比 | 助手味命中 | 语言不符 | Distinct-4 | 首3字不重 | 高频4-gram(≥2条) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for s in strategies:
        st = stats.get(s, {})
        ngs = ", ".join(f"`{g}`×{c}" for g, c in st.get("top_4grams", [])) or "-"
        lines.append(
            f"| {s} | {st.get('n', 0)} | {st.get('errors', 0)} | "
            f"{st.get('median_chars', 0)} | {st.get('gt60_pct', 0)}% | "
            f"{st.get('assistant_smell_pct', 0)}% | {st.get('lang_mismatch', 0)} | "
            f"{st.get('distinct_4', 0)} | {st.get('uniq_opener_pct', 0)}% | {ngs} |"
        )
    lines.append("")
    lines.append("## 逐题对照")
    lines.append("")
    for it in items:
        lines.append(f"### `{it['id']}` ({it['bucket']}, {it['lang']})")
        lines.append(f"**问**：{it['text']}")
        lines.append("")
        for s in strategies:
            r = by_key.get((it["id"], s), {})
            tag = f" [act={r.get('act_id')}]" if r.get("act_id") and r.get("act_id") != "none" else ""
            if r.get("error"):
                body = f"*(ERROR: {r['error']})*"
            else:
                body = (r.get("text") or "").replace("\n", " / ")
            lines.append(f"- **{s}**{tag} ({len(r.get('text') or '')}字): {body}")
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3-8B")
    ap.add_argument("--exp", default="round1")
    ap.add_argument("--strategies", default="S0_baseline,S1_direct_friend,S2_script_chat,S3_script_plus_act")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-cache", action="store_true")
    args = ap.parse_args()

    strategies = [s.strip() for s in args.strategies.split(",") if s.strip()]
    items = load_jsonl(os.path.join(HERE, "test_set.jsonl"))
    if args.limit > 0:
        items = items[: args.limit]

    run_dir = os.path.join(HERE, "runs", args.exp)
    os.makedirs(run_dir, exist_ok=True)
    cache_path = os.path.join(HERE, "runs", "_cache.jsonl")
    provider = OpenAICompatProvider(model=args.model, cache_path=cache_path)

    results = []
    t0 = time.time()
    for si, sname in enumerate(strategies):
        fn = STRATEGIES[sname]
        rng = random.Random(args.seed + si * 97)
        for it in items:
            msgs, opt = fn(it, rng)
            res = provider.chat(
                msgs,
                max_tokens=opt["max_tokens"],
                temperature=opt["temperature"],
                use_cache=not args.no_cache,
            )
            txt = res["text"]
            if sname.startswith(("S2_", "S3_")):
                txt = clean_script_reply(txt)
            rec = {
                "id": it["id"],
                "bucket": it["bucket"],
                "lang": it["lang"],
                "strategy": sname,
                "act_id": opt.get("act_id", "none"),
                "text": txt,
                "raw": res["raw"],
                "had_think": res["had_think"],
                "finish_reason": res["finish_reason"],
                "usage": res["usage"],
                "latency_s": res["latency_s"],
                "cached": res["cached"],
                "error": res["error"],
            }
            results.append(rec)
            mark = "C" if res["cached"] else ("E" if res["error"] else ".")
            print(f"{mark} {sname} {it['id']} ({len(txt)} chars, {res['latency_s']}s)", flush=True)

    stats = summarize(results)
    out_jsonl = os.path.join(run_dir, "outputs.jsonl")
    with open(out_jsonl, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    md = render_compare_md(args.exp, args.model, strategies, items, results, stats)
    out_md = os.path.join(run_dir, "compare.md")
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"\nDone in {time.time() - t0:.1f}s -> {out_md}", flush=True)
    for s, st in stats.items():
        print(f"  {s}: {st}", flush=True)


if __name__ == "__main__":
    main()
