"""v4 long-chat prototype (8-10 rounds) addressing batch205 findings:
1. Probabilistic length tiers (short 30% / medium 45% / fuller 25%) so replies
   have natural rhythm and substance without forcing every turn to be micro.
2. Anchor fade-out after round 2 + rolling topic-progression arcs (opening ->
   expand with new detail/subtopic -> pivot/wind down).
3. Windowed echo check (last 6 turns instead of full history) to stop GLM
   false-positive truncation, PLUS a topic-loop watchdog: if the same content
   bigrams dominate >=3 of the last 4 turns, force a smooth subtopic_pivot.
4. Minor cross-language glitch filter (e.g., stray ASCII word like 'away' in zh).
5. Same 65/35 cross pairing: Qwen3-8B A x GLM-4-9B B (65%) / GLM A x Qwen B (35%).
"""
import argparse
import collections
import json
import os
import random
import re
import time

from metrics import has_assistant_smell
from provider import OpenAICompatProvider, clean_script_reply

HERE = os.path.dirname(os.path.abspath(__file__))
A_POOL = json.load(open(os.path.join(HERE, "user_chat_pool_v1.json"), encoding="utf-8"))
B_POOL = json.load(open(os.path.join(HERE, "teacher_chat_pool_v1.json"), encoding="utf-8"))

QWEN = "Qwen/Qwen3-8B"
GLM = "THUDM/GLM-4-9B-0414"

# Probabilistic length tiers for BOTH speakers (gives real chat rhythm + ~3x token density)
LENGTH_TIERS_B_ZH = [
    ("short", 0.30, "短促随口（6到18字）", 48),
    ("medium", 0.45, "自然一两句（20到50字），带出你的反应或一个小细节", 96),
    ("fuller", 0.25, "稍微展开两三句（50到95字），顺手讲点自己的看法、小经历或具体感受，但依然口语、别像AI科普", 160),
]
LENGTH_TIERS_A_ZH = [
    ("short", 0.35, "短促一句（6到18字）", 48),
    ("medium", 0.45, "自然一两句（20到45字），带出新信息或具体情境", 90),
    ("fuller", 0.20, "稍微展开两三句（45到85字），可以顺口聊点自己碰到的细节或想法", 145),
]

# Conversation progression acts injected from round 3+ to prevent wheel-spinning
PROGRESSION_ACTS_B = [
    {"id": "prog.mini_story", "weight": 26, "instruction": "B 回应完顺手带一句自己平时类似的小经历或见闻，给对话加点新内容。"},
    {"id": "prog.new_angle", "weight": 24, "instruction": "B 不再重复上一轮的梗，换个接地气的小角度继续聊（比如成本、习惯、体验或现实麻烦）。"},
    {"id": "prog.ask_concrete", "weight": 20, "instruction": "B 顺着对方的话，问一个具体生活化的小问题，推动对话往下走。"},
    {"id": "prog.honest_take", "weight": 18, "instruction": "B 干脆表达一个实在的个人看法，别敷衍，也别长篇大论。"},
    {"id": "prog.bridge_subtopic", "weight": 12, "instruction": "B 用半句自然过渡，从刚才聊的某个词联想到相邻的日常话题。"},
]
PIVOT_ACT_B = {
    "id": "watchdog.subtopic_pivot",
    "instruction": "前面已经围绕同一件事聊了好几句了。B 先用半句接住 A 的话，然后自然过渡到一个新的日常相关小话题（比如另一件类似的事、平时习惯或接下来的打算），不要再重复刚才那个梗。",
}
PIVOT_ACT_A = {
    "id": "watchdog.a_pivot",
    "instruction": "前面已经围绕同一个词/梗绕了好几轮了。A 先简单应半句，然后用自然的过渡词引出一个新的具体生活细节或相邻话题，不要再重复之前的词。",
}

_STOP_BIGRAMS = set(
    "不是 就是 什么 怎么 这个 那个 一个 可以 觉得 还是 真的 有点 这么 那么 不会 没有 "
    "自己 我们 你们 他们 已经 因为 所以 但是 不过 如果 虽然 起来 下来 出来 进去 时候 "
    "现在 之前 以后 今天 明天 昨天 平时 确实 好像 估计 大概 应该 可能 肯定 随便 "
    "这周 那天 那家 晚上 早上 中午 还行 吃点 琢磨 饿了 带过 你家 我家 喜欢 懒得".split()
)
_EN_GLITCH_RE = re.compile(r"(?<![A-Za-z])(away|okay|yeah|sure|well|like)(?![A-Za-z])", re.I)


def _wc(rng, items):
    return rng.choices(items, weights=[x["weight"] for x in items], k=1)[0]


def _pick_tier(rng, tiers):
    x, acc = rng.random(), 0.0
    for name, p, desc, max_tok in tiers:
        acc += p
        if x < acc:
            return name, desc, max_tok
    name, _, desc, max_tok = tiers[-1]
    return name, desc, max_tok


def _content_bigrams(text):
    s = re.sub(r"[^\u4e00-\u9fff]", "", text or "")
    out = set()
    for i in range(max(0, len(s) - 1)):
        bg = s[i : i + 2]
        if bg not in _STOP_BIGRAMS:
            out.add(bg)
    return out


def _detect_topic_loop(hist, window=8, min_hits=4):
    """True when any non-stop bigram appears in >=min_hits of the last `window` messages."""
    recent = hist[-window:]
    if len(recent) < 6:
        return None
    cnt = collections.Counter()
    for _, msg in recent:
        for bg in _content_bigrams(msg):
            cnt[bg] += 1
    hot = [(bg, c) for bg, c in cnt.most_common(3) if c >= min_hits]
    return hot[0][0] if hot else None


def _four_grams(text):
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text or "").lower()
    if len(s) < 4:
        return {s} if s else set()
    return {s[i : i + 4] for i in range(len(s) - 3)}


def _is_echo_windowed(cand, hist, speaker, window_turns=6, thresh=0.50):
    """Windowed echo guard (fixes batch205 full-history false positives on GLM)."""
    cg = _four_grams(cand)
    if not cg:
        return True
    recent = hist[-window_turns * 2 :]
    targets = []
    if hist:
        targets.append(hist[-1][1])
    for r, msg in recent:
        if r == speaker:
            targets.append(msg)
    for t in targets:
        tg = _four_grams(t)
        if tg and len(cg & tg) / max(1, len(cg)) >= thresh:
            return True
    return False


def _has_zh_glitch(text):
    """Catch stray random English words injected inside Chinese sentences (e.g. 'away')."""
    if not text:
        return True
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    if cjk < 4:
        return False
    # Allow intentional short tech terms like Python/AI/API/WiFi; block stray filler words
    return bool(_EN_GLITCH_RE.search(text))


def _est_qwen_tokens(hist):
    # Conservative char-based proxy when local tokenizer JSON isn't present
    total = 0
    for _, m in hist:
        cjk = len(re.findall(r"[\u4e00-\u9fff]", m))
        rest = len(m) - cjk
        total += int(cjk * 0.72 + rest * 0.35) + 4
    return total


def gen_b4(provider, hist, bucket, rnd, anchor, mood_fixed, rng, allow_pivot=True):
    loop_word = _detect_topic_loop(hist, window=8, min_hits=4) if allow_pivot else None
    tier, tier_desc, max_tok = _pick_tier(rng, LENGTH_TIERS_B_ZH)
    dims = B_POOL["dimensions"]
    probs = B_POOL["optional_dim_probs"]
    # Strip anchor after round 2 so it never drags the chat back to dead topics
    bg_line = f"（背景参考，开场聊的是：{anchor}）\n" if rnd <= 2 else ""

    for att in range(3):
        if loop_word:
            act = PIVOT_ACT_B
            act_tag = f"loop_pivot({loop_word})"
        elif rnd <= 2:
            if rng.random() < B_POOL["_meta"].get("common_act_prob", 0.2):
                act = _wc(rng, B_POOL["common"])
            else:
                act = _wc(rng, B_POOL["buckets"][bucket])
            act_tag = act["id"]
        else:
            # Rounds 3+: blend progression acts (65%) + common (20%) + original bucket (15%)
            x = rng.random()
            if x < 0.65:
                act = _wc(rng, PROGRESSION_ACTS_B)
            elif x < 0.85:
                act = _wc(rng, B_POOL["common"])
            else:
                act = _wc(rng, B_POOL["buckets"][bucket])
            act_tag = act["id"]

        mood = mood_fixed if rng.random() < 0.7 else _wc(rng, dims["mood"])
        tone = _wc(rng, dims["tone"])
        bullets = [
            f"- 这句意图：{act['instruction']}",
            f"- 长度节奏：{tier_desc}",
            f"- 状态：{mood['zh']}",
            f"- 口吻：{tone['zh']}",
        ]
        if "stance_bias" in dims and rng.random() < probs.get("stance_bias", 0.45):
            bullets.append(f"- 倾向：{_wc(rng, dims['stance_bias'])['zh']}")
        if "focus_shift" in dims and rng.random() < 0.30 and not loop_word:
            fs = _wc(rng, [x for x in dims["focus_shift"] if x["id"] != "grab_one_word"])
            bullets.append(f"- 话头：{fs['zh']}")

        convo = "\n".join(("A：" if r == "A" else "B：") + m for r, m in hist[-10:])
        prompt = (
            "下面是两个普通朋友的微信聊天记录，请你替普通朋友 B 随手回下一句。\n"
            + bg_line
            + "要求：接住 A 上一句在干什么（问句先答一句或反问，吐槽先接情绪，玩笑接梗，陈述表个态或推进一点）；"
            "禁止只抓一个词复读敷衍，要给反应或新信息；B 不是AI、不是段子手、也不是专家，别讲道理、别用 markdown。\n"
            + "\n".join(bullets)
            + "\n只输出 B 发出的消息，不要加引号、不要写“B：”、不要续写 A。\n\n"
            + f"{convo}\nB："
        )
        res = provider.chat(
            [{"role": "user", "content": prompt}],
            max_tokens=max_tok,
            temperature=min(1.08, 0.90 + 0.06 * att),
            use_cache=False,
        )
        txt = clean_script_reply(res["text"])
        if (
            txt
            and not _is_echo_windowed(txt, hist, "B")
            and not has_assistant_smell(txt)
            and not _has_zh_glitch(txt)
        ):
            return txt, f"{act_tag}|{tier}", att, None
        last = (txt, f"{act_tag}|{tier}")
    return last[0], last[1], 3, "echo_or_glitch"


def gen_a4(provider, hist, rnd, mood_fixed, rng, allow_pivot=True):
    loop_word = _detect_topic_loop(hist, window=8, min_hits=4) if allow_pivot else None
    tier, tier_desc, max_tok = _pick_tier(rng, LENGTH_TIERS_A_ZH)
    dims = A_POOL["dimensions"]

    for att in range(3):
        if loop_word:
            act = PIVOT_ACT_A
            act_tag = f"loop_pivot({loop_word})"
        else:
            modes = list(A_POOL["_meta"]["mode_weights"].keys())
            weights = list(A_POOL["_meta"]["mode_weights"].values())
            mode = rng.choices(modes, weights=weights, k=1)[0]
            act = _wc(rng, A_POOL["modes"][mode])
            act_tag = f"{mode}:{act['id']}"

        mood = mood_fixed if rng.random() < 0.7 else _wc(rng, dims["a_mood"])
        tone = _wc(rng, dims["a_tone"])
        convo = "\n".join(("A：" if r == "A" else "B：") + m for r, m in hist[-10:])
        prompt = (
            "下面是两个普通朋友的微信聊天记录，请你替 A 发下一条消息。\n"
            "要求：A 不是在问AI助手，而是和熟人聊天。先接住 B 上一句的内容；"
            "想换话头时必须用半句自然过渡（联想、顺手一提），禁止生硬跳题，也别反复绕同一个梗。\n"
            f"- 这句方向：{act['instruction']}\n"
            f"- 长度节奏：{tier_desc}\n"
            f"- 心情：{mood['zh']}\n"
            f"- 口吻：{tone['zh']}\n"
            "不用 markdown，别刻意用 emoji，不要复读上一句。只输出 A 发出的消息，不要加引号或“A：”。\n\n"
            f"{convo}\nA："
        )
        res = provider.chat(
            [{"role": "user", "content": prompt}],
            max_tokens=max_tok,
            temperature=min(1.08, 0.92 + 0.06 * att),
            use_cache=False,
        )
        txt = clean_script_reply(res["text"])
        if txt and "\n" in txt:
            # Drop leading echoed lines (e.g. A3 repeating A2 on line 1)
            parts = [p.strip() for p in txt.splitlines() if p.strip()]
            if len(parts) >= 2 and _is_echo_windowed(parts[0], hist, "A", thresh=0.45):
                txt = "\n".join(parts[1:])
        if txt and not _is_echo_windowed(txt, hist, "A") and not _has_zh_glitch(txt):
            return txt, f"{act_tag}|{tier}", att, None
        last = (txt, f"{act_tag}|{tier}")
    return last[0], last[1], 3, "echo_or_glitch"


def run_one(providers, seed, bucket, group, rounds, rng):
    a_name, b_name = (QWEN, GLM) if group == "qwenA_glmB" else (GLM, QWEN)
    pa, pb = providers[a_name], providers[b_name]
    anchor = seed["text"][:40]
    b_mood = _wc(rng, B_POOL["dimensions"]["mood"])
    a_mood = _wc(rng, A_POOL["dimensions"]["a_mood"])
    hist = [("A", seed["text"])]
    turns = []
    pivots = 0
    last_pivot_r = -99
    for r in range(1, rounds + 1):
        b_txt, b_tag, br, b_err = gen_b4(
            pb, hist, bucket, r, anchor, b_mood, rng,
            allow_pivot=(r - last_pivot_r >= 2),
        )
        if "loop_pivot" in b_tag:
            pivots += 1
            last_pivot_r = r
        hist.append(("B", b_txt))
        turns.append({"round": r, "a": hist[-2][1], "b": b_txt, "b_tag": b_tag, "b_err": b_err, "b_ret": br})
        if r == rounds:
            break
        a_txt, a_tag, ar, a_err = gen_a4(
            pa, hist, r + 1, a_mood, rng,
            allow_pivot=((r + 1) - last_pivot_r >= 2),
        )
        if "loop_pivot" in a_tag:
            pivots += 1
            last_pivot_r = r + 1
        hist.append(("A", a_txt))
        turns[-1]["a_next_tag"] = a_tag
        turns[-1]["a_next_err"] = a_err
        turns[-1]["a_next_ret"] = ar
    return {
        "id": seed["id"],
        "bucket": bucket,
        "group": group,
        "rounds": len(turns),
        "est_tokens": _est_qwen_tokens(hist),
        "pivots": pivots,
        "turns": turns,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", default="round9_v4_long")
    ap.add_argument("--rounds", type=int, default=9)
    ap.add_argument("--seed", type=int, default=2030)
    args = ap.parse_args()

    items = [
        json.loads(l)
        for l in open(os.path.join(HERE, "test_set.jsonl"), encoding="utf-8")
        if l.strip()
    ]
    zh_items = [x for x in items if x["lang"] == "zh"]
    # Pick 6 diverse seeds across all 5 buckets, 65/35 cross (4 qwenA_glmB + 2 glmA_qwenB)
    picks = [
        (next(x for x in zh_items if x["id"] == "math_02"), "math_hard", "qwenA_glmB"),
        (next(x for x in zh_items if x["id"] == "know_02"), "rare_knowledge", "qwenA_glmB"),
        (next(x for x in zh_items if x["id"] == "task_01"), "complex_task", "glmA_qwenB"),
        (next(x for x in zh_items if x["id"] == "vent_01"), "vent_emotion", "qwenA_glmB"),
        (next(x for x in zh_items if x["id"] == "chat_03"), "banter_chat", "qwenA_glmB"),
        (next(x for x in zh_items if x["id"] == "know_01"), "rare_knowledge", "glmA_qwenB"),
    ]
    providers = {
        QWEN: OpenAICompatProvider(model=QWEN),
        GLM: OpenAICompatProvider(model=GLM),
    }
    rng = random.Random(args.seed)
    t0 = time.time()
    dias = []
    for seed, bucket, group in picks:
        d = run_one(providers, seed, bucket, group, args.rounds, rng)
        dias.append(d)
        print(
            f"[done] {d['id']} ({d['group']}) rounds={d['rounds']} est_tok={d['est_tokens']} pivots={d['pivots']}",
            flush=True,
        )

    b_lens = sorted(len(t["b"]) for d in dias for t in d["turns"])
    a_lens = sorted(len(t["a"]) for d in dias for t in d["turns"])
    toks = sorted(d["est_tokens"] for d in dias)
    b_errs = sum(bool(t["b_err"]) for d in dias for t in d["turns"])
    total_b = len(b_lens)
    smell = sum(has_assistant_smell(t["b"]) for d in dias for t in d["turns"])

    lines = [
        f"# v4 加长抗车轱辘实测（{args.rounds}轮 × {len(dias)}条，交叉65/35）",
        f"- 耗时：{time.time() - t0:.1f}s",
        f"- **估算 token**：中位 `{toks[len(toks)//2]}` / 范围 `{toks[0]}–{toks[-1]}`（对照 batch205 的 20 轮中位仅 550–628 tok）",
        f"- **B 字数**：中位 `{b_lens[len(b_lens)//2]}` / p90 `{b_lens[int(len(b_lens)*0.9)]}` / max `{b_lens[-1]}`",
        f"- **A 字数**：中位 `{a_lens[len(a_lens)//2]}` / p90 `{a_lens[int(len(a_lens)*0.9)]}` / max `{a_lens[-1]}`",
        f"- **B 助手味**：`{smell}/{total_b}` | **B echo/glitch 失败**：`{b_errs}/{total_b}` | **loop_pivot 触发**：`{sum(d['pivots'] for d in dias)}` 次",
        "",
    ]
    for d in dias:
        lines.append(f"## `{d['id']}` ({d['bucket']}, `{d['group']}`, ~{d['est_tokens']} tok, pivots={d['pivots']})")
        for t in d["turns"]:
            lines.append(f"- **A{t['round']}**: {t['a']}")
            lines.append(f"- **B{t['round']}** [{t['b_tag']}] ({len(t['b'])}字): {t['b']}")
        lines.append("")

    out_dir = os.path.join(HERE, "runs", args.exp)
    os.makedirs(out_dir, exist_ok=True)
    out_md = os.path.join(out_dir, "dialogues.md")
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"Saved -> {out_md}", flush=True)


if __name__ == "__main__":
    main()
