"""CLI runner for the production multi-provider bubble-free distillation engine.

Examples:
  # Dry-run with mock endpoints (no API cost)
  python3 chat-lab/engine/run_prod.py --mock --limit 10 --rounds 9 --out /tmp/mock_out.jsonl

  # Real multi-provider run (keys via env vars only)
  SF_API_KEY=... SN_API_KEY=... python3 chat-lab/engine/run_prod.py \\
    --config chat-lab/engine/config.example.json \\
    --seeds chat-lab/test_set.jsonl \\
    --out chat-lab/runs/prod_out.jsonl
"""
import argparse
import json
import os
import signal
import sys
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from engine.endpoint import EndpointState
from engine.pipeline import AsyncDistillPipeline
from engine.scheduler import MultiTokenScheduler


def _load_seeds(path, limit=0):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("lang", r.get("target_lang", "zh")) != "zh":
                continue
            rows.append(r)
            if limit > 0 and len(rows) >= limit:
                break
    return rows


def _make_mock_scheduler():
    replies = [
        "这事儿我也挺懵的，昨天刚遇上类似的，差点没绷住。",
        "行吧，那你今晚打算吃啥？我正纠结要不要下楼买面条。",
        "哈哈确实，换我也懒得折腾，先歇会儿再说呗。",
        "刚才路过便利店还看到打折的饭团，顺手拿了两个当明早的。",
        "没啥大事，就是最近工作节奏有点快，周末只想在家躺平。",
        "我一般不咋管这些细节，差不多能用就行，省得头疼。",
    ]
    ctr = {"n": 0}
    lk = threading.Lock()

    nouns = "橙子 苹果 葡萄 香蕉 咖啡 奶茶 泡面 饺子 烧烤 火锅 绿萝 多肉 电影 音乐 书本 耳机 键盘 鼠标 操场 地铁 公交 晚霞 暴雨 微风".split()
    verbs = "路过 遇到 想起 试了 买了 看了 听了 聊到 碰上 顺手 刚去 准备".split()

    def mock_tx(ep, payload, timeout):
        with lk:
            i = ctr["n"]
            ctr["n"] += 1
        a = nouns[i % len(nouns)]
        b = nouns[(i * 7 + 3) % len(nouns)]
        c = verbs[(i * 5 + 1) % len(verbs)]
        txt = f"听着{c}{a}和{b}还蛮有意思的，第{i}回聊到这事儿挺让人好奇。"
        return {
            "choices": [{"message": {"content": txt}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 24},
        }

    return MultiTokenScheduler([
        EndpointState("mock:fastA:k0", "mock", "fast", "http://mock", "k", roles=("A", "B"),
                      max_concurrency=8, transport=mock_tx),
        EndpointState("mock:fastB:k0", "mock", "fast2", "http://mock", "k", roles=("B",),
                      max_concurrency=8, transport=mock_tx),
    ])


def main():
    cfg_dir = os.path.join(HERE, "config")
    ap = argparse.ArgumentParser()
    ap.add_argument("--providers", default=os.path.join(cfg_dir, "providers.example.json"))
    ap.add_argument("--models", default=os.path.join(cfg_dir, "models.example.json"))
    ap.add_argument("--pipeline", default=os.path.join(cfg_dir, "pipeline.example.json"))
    ap.add_argument("--config", default="", help="Legacy single-file config override (optional)")
    ap.add_argument("--seeds", default=os.path.join(HERE, "test_set.jsonl"))
    ap.add_argument("--out", default=os.path.join(HERE, "runs", "prod_out.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--rounds", type=int, default=0)
    ap.add_argument("--max-active", type=int, default=0)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--no-failover", action="store_true")
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--mock", action="store_true")
    args = ap.parse_args()

    pcfg = {}
    if not args.mock:
        if args.config:
            cfg = json.load(open(args.config, encoding="utf-8"))
            pcfg = cfg.get("pipeline", {})
            scheduler = MultiTokenScheduler.from_config(
                cfg, allow_missing_keys=True, composition=pcfg.get("composition")
            )
        else:
            providers_cfg = json.load(open(args.providers, encoding="utf-8"))
            models_cfg = json.load(open(args.models, encoding="utf-8"))
            if os.path.exists(args.pipeline):
                pcfg = json.load(open(args.pipeline, encoding="utf-8"))
            scheduler = MultiTokenScheduler.from_files(
                providers_cfg,
                models_cfg,
                allow_missing_keys=True,
                composition=pcfg.get("composition"),
            )
    else:
        scheduler = _make_mock_scheduler()
    stop_event = threading.Event()

    def _handle_sig(_sig, _frame):
        print("[signal] graceful stop requested; finishing in-flight writes...", flush=True)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    pipe = AsyncDistillPipeline(
        scheduler=scheduler,
        out_path=args.out,
        max_active_dialogues=args.max_active or pcfg.get("max_active_dialogues", 32),
        max_workers=args.workers or pcfg.get("max_workers", 24),
        rounds=args.rounds or pcfg.get("rounds", 9),
        max_quality_retries=pcfg.get("max_quality_retries", 2),
        max_api_retries=pcfg.get("max_api_retries", 4),
        allow_failover=(not args.no_failover) and pcfg.get("allow_failover", True),
        min_usable_rounds=pcfg.get("min_usable_rounds", 5),
        seed=pcfg.get("seed", 20261225),
        telemetry_interval_s=pcfg.get("telemetry_interval_s", 10.0),
        stop_event=stop_event,
    )
    seeds = _load_seeds(args.seeds, limit=args.limit)
    summary = pipe.run(seeds, resume=not args.no_resume)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
