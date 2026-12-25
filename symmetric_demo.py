"""Symmetric multi-turn demo: friend A (user_chat_pool_v1.json) x friend B (teacher_chat_pool_v1.json)."""
import argparse
import json
import os
import random

from provider import OpenAICompatProvider, clean_script_reply

HERE = os.path.dirname(os.path.abspath(__file__))
A_POOL = json.load(open(os.path.join(HERE, "user_chat_pool_v1.json"), encoding="utf-8"))
B_POOL = json.load(open(os.path.join(HERE, "teacher_chat_pool_v1.json"), encoding="utf-8"))


def _wc(rng, items):
    return rng.choices(items, weights=[x["weight"] for x in items], k=1)[0]


import re


def _four_grams(text):
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text or "").lower()
    if len(s) < 4:
        return {s} if s else set()
    return {s[i : i + 4] for i in range(len(s) - 3)}


def _is_echo(cand, hist, speaker, thresh=0.45):
    cg = _four_grams(cand)
    if not cg:
        return True
    # Check against immediately preceding turn and all prior turns of same speaker
    targets = []
    if hist:
        targets.append(hist[-1][1])
    for r, msg in hist:
        if r == speaker:
            targets.append(msg)
    for t in targets:
        tg = _four_grams(t)
        if not tg:
            continue
        if len(cg & tg) / max(1, len(cg)) >= thresh:
            return True
    return False


def gen_a(provider, hist, rng, max_retry=2):
    modes = list(A_POOL["_meta"]["mode_weights"].keys())
    weights = list(A_POOL["_meta"]["mode_weights"].values())
    last_txt, last_tag, retries = "", "", 0
    for att in range(max_retry + 1):
        mode = rng.choices(modes, weights=weights, k=1)[0]
        act = _wc(rng, A_POOL["modes"][mode])
        dims = A_POOL["dimensions"]
        m = _wc(rng, dims["a_mood"])
        s = _wc(rng, dims["a_shape"])
        t = _wc(rng, dims["a_tone"])
        convo = "\n".join(("A：" if r == "A" else "B：") + msg for r, msg in hist)
        prompt = (
            "下面是两个普通朋友的微信聊天记录，请你替 A 发下一条消息。\n"
            "A 不是在问AI助手，只是随手和熟人聊天（可以接话、吐槽、抬杠、歪楼，也可以偶尔问个问题或甩个麻烦事给 B）。\n"
            f"- 这句方向：{act['instruction']}\n"
            f"- 心情：{m['zh']}\n"
            f"- 节奏：{s['zh']}（不超过30字）\n"
            f"- 口吻：{t['zh']}\n"
            "不用 markdown，别刻意用 emoji，不要复读上一句。只输出 A 发出的消息，不要加引号或“A：”。\n\n"
            f"{convo}\nA："
        )
        res = provider.chat([{"role": "user", "content": prompt}], max_tokens=60, temperature=min(1.1, 0.95 + 0.05 * att), use_cache=False)
        txt = clean_script_reply(res["text"])
        tag = f"{mode}:{act['id']}"
        last_txt, last_tag, retries = txt, tag, att
        if txt and not _is_echo(txt, hist, "A"):
            return txt, tag, retries
    return last_txt, last_tag, retries


def gen_b(provider, hist, bucket, rng, max_retry=2):
    meta = B_POOL["_meta"]
    dims = B_POOL["dimensions"]
    probs = B_POOL["optional_dim_probs"]
    last_txt, last_tag, retries = "", "", 0
    for att in range(max_retry + 1):
        if rng.random() < meta.get("common_act_prob", 0.2):
            act = _wc(rng, B_POOL["common"])
        else:
            act = _wc(rng, B_POOL["buckets"][bucket])
        chosen = {
            "mood": _wc(rng, dims["mood"]),
            "shape": _wc(rng, dims["shape"]),
            "tone": _wc(rng, dims["tone"]),
        }
        for k, p in probs.items():
            if rng.random() < p:
                chosen[k] = _wc(rng, dims[k])
        bullets = [
            f"- 这句意图：{act['instruction']}",
            f"- 状态：{chosen['mood']['zh']}",
            f"- 节奏：{chosen['shape']['zh']}（不超过35字）",
            f"- 口吻：{chosen['tone']['zh']}",
        ]
        if "energy" in chosen:
            bullets.append(f"- 精力：{chosen['energy']['zh']}")
        if "stance_bias" in chosen:
            bullets.append(f"- 倾向：{chosen['stance_bias']['zh']}")
        if "focus_shift" in chosen:
            bullets.append(f"- 话头：{chosen['focus_shift']['zh']}")
        convo = "\n".join(("A：" if r == "A" else "B：") + msg for r, msg in hist)
        prompt = (
            "下面是两个普通朋友的微信聊天记录，请你替普通朋友 B 随手回下一句。\n"
            "B 不是AI、不是段子手、也不是专家：别刻意抖机灵、别硬造比喻、别讲道理、别复读上一句。\n"
            + "\n".join(bullets)
            + "\n只输出 B 发出的消息，不要加引号、不要写“B：”、不要续写 A、不用 markdown。\n\n"
            f"{convo}\nB："
        )
        res = provider.chat([{"role": "user", "content": prompt}], max_tokens=70, temperature=min(1.1, 0.94 + 0.05 * att), use_cache=False)
        txt = clean_script_reply(res["text"])
        tag = f"{act['id']}|{chosen['mood']['id']}|{chosen['shape']['id']}"
        last_txt, last_tag, retries = txt, tag, att
        if txt and not _is_echo(txt, hist, "B"):
            return txt, tag, retries
    return last_txt, last_tag, retries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3-8B")
    ap.add_argument("--exp", default="round6_symmetric")
    ap.add_argument("--turns", type=int, default=4)
    ap.add_argument("--seed", type=int, default=2028)
    args = ap.parse_args()

    items = {r["id"]: r for r in (json.loads(l) for l in open(os.path.join(HERE, "test_set.jsonl"), encoding="utf-8") if l.strip())}
    conv_ids = ["math_02", "know_02", "task_01", "vent_01", "chat_03"]
    provider = OpenAICompatProvider(model=args.model)
    rng = random.Random(args.seed)

    total_retries = 0
    lines = [f"# 双向零例句组合多轮演示（A=user_chat_pool_v1 × B=teacher_chat_pool_v1）", f"- 模型：`{args.model}`（含 4-gram 复读拦截）", ""]
    for cid in conv_ids:
        it = items[cid]
        hist = [("A", it["text"])]
        lines.append(f"## `{cid}` ({it['bucket']})")
        lines.append(f"- **A1** [seed]: {it['text']}")
        for t in range(args.turns):
            b_txt, b_tag, br = gen_b(provider, hist, it["bucket"], rng)
            total_retries += br
            rtag = f" r={br}" if br else ""
            hist.append(("B", b_txt))
            lines.append(f"- **B{t + 1}** [{b_tag}{rtag}] ({len(b_txt)}字): {b_txt}")
            if t < args.turns - 1:
                a_txt, a_tag, ar = gen_a(provider, hist, rng)
                total_retries += ar
                atag = f" r={ar}" if ar else ""
                hist.append(("A", a_txt))
                lines.append(f"- **A{t + 2}** [{a_tag}{atag}] ({len(a_txt)}字): {a_txt}")
        lines.append("")

    out_dir = os.path.join(HERE, "runs", args.exp)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "dialogues.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"Done (echo_retries={total_retries}) -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
