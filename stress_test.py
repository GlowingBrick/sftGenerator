"""Round 4 stress tests for chat-lab:
1) Same-prompt collapse test (K draws per prompt)
2) 3-turn multi-turn drift test (does friend B stay human on turns 2 & 3?)
"""
import argparse
import json
import os
import random
import re
from collections import Counter

from metrics import has_assistant_smell
from prompts import STRATEGIES, TEACHER_ACTS_V2, _NAT_SHAPES_ZH, _NAT_TONES_ZH, _NAT_VIBES_ZH
from provider import OpenAICompatProvider, clean_script_reply

HERE = os.path.dirname(os.path.abspath(__file__))


def load_items():
    with open(os.path.join(HERE, "test_set.jsonl"), encoding="utf-8") as f:
        return {r["id"]: r for r in (json.loads(l) for l in f if l.strip())}


def run_collapse(provider, items, strategy, draws=6, seed=99):
    fn = STRATEGIES[strategy]
    prompt_ids = ["math_01", "know_02", "vent_01", "chat_03"]
    lines = [f"# 同题重复抽样抗塌缩测试：{strategy} (每题 {draws} 次)", ""]
    all_texts = []
    for pi, pid in enumerate(prompt_ids):
        it = items[pid]
        rng = random.Random(seed + pi * 31)
        texts = []
        lines.append(f"## `{pid}` ({it['bucket']})")
        lines.append(f"**A**：{it['text']}")
        lines.append("")
        for k in range(draws):
            msgs, opt = fn(it, rng)
            res = provider.chat(msgs, max_tokens=opt["max_tokens"], temperature=opt["temperature"], use_cache=False)
            t = clean_script_reply(res["text"])
            texts.append(t)
            all_texts.append(t)
            lines.append(f"{k + 1}. [{opt.get('act_id', '')}] ({len(t)}字) {t}")
        uniq = len(set(texts))
        openers = len({re.sub(r'\s+', '', t)[:3] for t in texts if t})
        lines.append(f"\n> 本题完全不重复：{uniq}/{draws}，首3字不重复：{openers}/{draws}\n")
    # Global 4-gram check
    ng = Counter()
    total = 0
    for t in all_texts:
        s = re.sub(r"\s+", "", t)
        seen = set()
        for i in range(max(0, len(s) - 3)):
            g = s[i : i + 4]
            total += 1
            if g not in seen:
                seen.add(g)
                ng[g] += 1
    d4 = round(len(ng) / total, 3) if total else 0.0
    top = [(g, c) for g, c in ng.most_common(8) if c >= 2]
    assist = sum(has_assistant_smell(t) for t in all_texts)
    summary = f"**全局**: {len(all_texts)} 条 | Distinct-4 = `{d4}` | 助手味 = `{assist}/{len(all_texts)}` | 高频4-gram: {top}"
    lines.insert(2, summary)
    lines.insert(3, "")
    return "\n".join(lines), summary


def _friend_a_followup(provider, hist, bucket):
    convo = "\n".join(("A：" if r == "A" else "B：") + m for r, m in hist)
    prompt = (
        "下面是一段两个普通朋友的微信聊天记录，请你接着写 A 的下一句。\n"
        "A 只是普通人，随口追问、吐槽、接梗或回怼一句（8到25字），口语自然，不要总结。\n"
        "只输出 A 说的话，不要加引号或“A：”。\n\n"
        f"{convo}\nA："
    )
    res = provider.chat([{"role": "user", "content": prompt}], max_tokens=50, temperature=0.95, use_cache=False)
    return clean_script_reply(res["text"])


def _friend_b_turn(provider, hist, bucket, rng, strategy="S6_natural_script"):
    pool = TEACHER_ACTS_V2[bucket]
    act = rng.choices(pool, weights=[a["weight"] for a in pool], k=1)[0]
    convo = "\n".join(("A：" if r == "A" else "B：") + m for r, m in hist)
    if strategy == "S7_ultra_plain":
        prompt = (
            "两个普通熟人在微信里随手聊天。B 只是普通人，懒得长篇大论，也不会装懂。\n"
            f"这轮 B 的方向：{act['instruction']}\n"
            "像真人随手打的字一样平实自然，别刻意幽默，别复读前面说过的话，不超过30字。只输出 B 说的话。\n\n"
            f"{convo}\nB："
        )
    else:
        vibe = rng.choice(_NAT_VIBES_ZH)
        shape = rng.choice(_NAT_SHAPES_ZH)
        tone = rng.choice(_NAT_TONES_ZH)
        prompt = (
            "下面是两个普通朋友的微信聊天记录，请你替 B 随手回下一句。\n"
            "B 不是AI、不是段子手、也不是专家：别刻意抖机灵、别硬造比喻、别讲道理、别复读自己上一句。\n"
            f"- 这句意图：{act['instruction']}\n"
            f"- 状态：{vibe}\n"
            f"- 节奏：{shape}（不超过35字）\n"
            f"- 口吻：{tone}\n"
            "只输出 B 发出的那一句消息，不要加引号、不要写“B：”、不要续写 A。\n\n"
            f"{convo}\nB："
        )
    res = provider.chat([{"role": "user", "content": prompt}], max_tokens=65, temperature=0.92, use_cache=False)
    return clean_script_reply(res["text"]), act["id"]


def run_multiturn(provider, items, strategy="S6_natural_script", turns=3, seed=77):
    conv_ids = ["math_02", "know_01", "vent_01", "chat_02"]
    rng = random.Random(seed)
    lines = [f"# 3轮短多轮退化测试：{strategy}", ""]
    for cid in conv_ids:
        it = items[cid]
        hist = [("A", it["text"])]
        lines.append(f"## `{cid}` ({it['bucket']})")
        lines.append(f"- **A1**: {it['text']}")
        for t in range(turns):
            b_txt, act_id = _friend_b_turn(provider, hist, it["bucket"], rng, strategy=strategy)
            hist.append(("B", b_txt))
            lines.append(f"- **B{t + 1}** [{act_id}] ({len(b_txt)}字): {b_txt}")
            if t < turns - 1:
                a_txt = _friend_a_followup(provider, hist, it["bucket"])
                hist.append(("A", a_txt))
                lines.append(f"- **A{t + 2}**: {a_txt}")
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3-8B")
    ap.add_argument("--strategy", default="S6_natural_script")
    ap.add_argument("--exp", default="round4_stress")
    ap.add_argument("--draws", type=int, default=6)
    args = ap.parse_args()

    out_dir = os.path.join(HERE, "runs", args.exp)
    os.makedirs(out_dir, exist_ok=True)
    provider = OpenAICompatProvider(model=args.model)
    items = load_items()

    col_md, col_sum = run_collapse(provider, items, args.strategy, draws=args.draws)
    with open(os.path.join(out_dir, f"collapse_{args.strategy}.md"), "w", encoding="utf-8") as f:
        f.write(col_md)
    print(f"Collapse done: {col_sum}", flush=True)

    mt_md = run_multiturn(provider, items, strategy=args.strategy)
    with open(os.path.join(out_dir, f"multiturn_{args.strategy}.md"), "w", encoding="utf-8") as f:
        f.write(mt_md)
    print(f"Multiturn done -> {out_dir}", flush=True)


if __name__ == "__main__":
    main()
