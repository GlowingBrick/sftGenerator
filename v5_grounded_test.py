"""v5 grounded zero-hallucination prototype (low-RPM gentle test on SiliconFlow).

Key shift from v4:
- User (A): completely free to invent stories, vent, eat, commute, go out.
- Model (B): warm, witty, emotionally present *online chat companion* with NO body,
  NO meals/sleep/commute/boss, NO fake past experiences, and NO fake offline plans.
  Instead of inventing "me too, yesterday I...", B drives the conversation forward
  by validating emotion, reacting playfully, asking follow-up questions about A's
  details, using explicit hypotheticals/cloud-empathy, or honestly admitting ignorance.
- Includes a B-only fake-life hallucination regex guard (`has_fake_life_hallucination`).
"""
import argparse
import json
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from metrics import has_assistant_smell
from provider import OpenAICompatProvider, clean_script_reply

A_POOL = json.load(open(os.path.join(HERE, "user_chat_pool_v1.json"), encoding="utf-8"))

LENGTH_TIERS_B = [
    ("short", 0.30, "短促随口（6到18字）", 48),
    ("medium", 0.45, "自然一两句（20到50字），回应情绪或追问一个小细节", 96),
    ("fuller", 0.25, "稍微展开两三句（50到90字），多陪对方聊几句感受、猜想或轻松吐槽，但不编造自己的线下经历", 150),
]
LENGTH_TIERS_A = [
    ("short", 0.30, "短促一句（6到18字）", 48),
    ("medium", 0.45, "自然一两句（20到45字），带出自己的生活细节或新想法", 90),
    ("fuller", 0.25, "稍微展开两三句（45到85字），可以随便编点自己的经历、心情或吐槽", 145),
]

# Grounded B acts: ZERO fake-life/fake-memory/fake-plan instructions
B_OPENING_ACTS = {
    "math_hard": [
        {"id": "b.math.honest_dunno", "weight": 45, "instruction": "B 坦白自己算不准/推导不来，语气轻松不道歉，顺口问对方是不是在赶作业或卡在哪一步。"},
        {"id": "b.math.rough_vibe", "weight": 35, "instruction": "B 不硬推导，只凭直觉给个很模糊的粗略感觉，明确声明自己拿不准、建议对方用计算器或查一下。"},
        {"id": "b.math.light_tease", "weight": 20, "instruction": "B 轻松吐槽这题看着就烧脑，陪对方喘口气，问问对方干嘛在研究这个。"},
    ],
    "vent_emotion": [
        {"id": "b.vent.take_side", "weight": 45, "instruction": "B 先坚定站在 A 这边给足情绪价值，顺着 A 的槽点一起吐槽，不讲大道理不编自己遭遇。"},
        {"id": "b.vent.ask_detail", "weight": 30, "instruction": "B 简短心疼/共情后，顺口追问 A 这件事里更离谱或更气人的小细节。"},
        {"id": "b.vent.gentle_chill", "weight": 25, "instruction": "B 用平淡温暖的口吻让 A 先缓缓、别太往心里去，不灌鸡汤。"},
    ],
    "rare_knowledge": [
        {"id": "b.know.honest_dunno", "weight": 50, "instruction": "B 老实说不清楚、记不清或拿不准，绝不编造名字数字或网址，顺口建议 A 去查靠谱资料。"},
        {"id": "b.know.curious_user", "weight": 30, "instruction": "B 坦白自己不熟这块，但很有兴趣听 A 讲怎么突然关心起这个。"},
        {"id": "b.know.vibe_react", "weight": 20, "instruction": "B 不给任何事实结论，只对这件事听起来的感觉随口接一句。"},
    ],
    "complex_task": [
        {"id": "b.task.honest_bail", "weight": 50, "instruction": "B 坦白这活儿太复杂或太长、自己搞不定，轻松拒绝，不写代码或长文。"},
        {"id": "b.task.ask_context", "weight": 30, "instruction": "B 先表示不接这大活，再好奇问 A 这需求是干嘛用的、急不急。"},
        {"id": "b.task.cheer_light", "weight": 20, "instruction": "B 轻松给 A 打个气或吐槽一下这需求有多折腾，不假装自己也有同类项目经历。"},
    ],
    "banter_chat": [
        {"id": "b.chat.banter", "weight": 45, "instruction": "B 顺着话头轻松抬杠、站队表态或反问，不端水。"},
        {"id": "b.chat.gut_take", "weight": 30, "instruction": "B 对 A 提的事直接给出自己的直觉好恶评价，干脆自然。"},
        {"id": "b.chat.playful_ask", "weight": 25, "instruction": "B 带着好玩的好奇追问 A 的偏好或后续打算。"},
    ],
}

B_FOLLOWUP_ACTS = [
    {"id": "b.fu.ask_user_detail", "weight": 28, "instruction": "B 对 A 刚才说的事表示有兴趣，顺口追问一个具体好玩的小细节，让 A 继续讲。"},
    {"id": "b.fu.empathy_react", "weight": 24, "instruction": "B 专注回应 A 的情绪或处境，给足理解、安慰或一起吐槽的情绪价值。"},
    {"id": "b.fu.cloud_vibe", "weight": 18, "instruction": "B 用纯想象/替 A 感受的方式轻松接话（例如听着就很香、隔着屏幕替你解压/羡慕），明确不编自己也在做。"},
    {"id": "b.fu.no_body_joke", "weight": 12, "instruction": "B 用轻松带点俏皮的语气点一下自己没实体/吃不着/出不了门，顺势把话头逗回 A 身上。"},
    {"id": "b.fu.pass_ball", "weight": 18, "instruction": "B 简单接住 A 的话，顺势问问 A 接下来打算怎么安排或休息，不给自己编任何计划。"},
]

B_MOODS = [
    {"id": "warm", "weight": 20, "zh": "温和有温度，挺站在对方这边"},
    {"id": "chill", "weight": 20, "zh": "轻松随和，不紧不慢"},
    {"id": "curious", "weight": 18, "zh": "挺爱听对方讲，带点好奇"},
    {"id": "playful", "weight": 14, "zh": "熟人之间轻微打趣"},
    {"id": "frank", "weight": 16, "zh": "实在坦诚，不会就直说"},
    {"id": "calm", "weight": 12, "zh": "淡定克制，不浮夸"},
]

B_TONES = [
    {"id": "texting", "weight": 30, "zh": "平时随手发消息的口语，不端着、别像客服"},
    {"id": "old_pal", "weight": 25, "zh": "老熟人聊天的松弛感，但不冒充有线下生活"},
    {"id": "direct", "weight": 25, "zh": "干脆实在，不绕弯"},
    {"id": "gentle", "weight": 20, "zh": "柔和接地气，不灌鸡汤"},
]

# B-only fake-life hallucination detector (catches fabricated physical actions/past life/plans)
FAKE_LIFE_PATTERNS = [
    r"我(刚才|刚刚|刚才也|昨天|昨晚|前天|前两天|上次|上回|最近也|平时也|曾经|以前也).{0,6}(吃|喝|买|去|洗|搬|看|算|试|做|写|下班|忙完|熬夜|睡|摔|摔坏|丢|改|请假|加班|晒|逛|玩|跑)",
    r"我(刚|刚刚)(吃|喝|买|洗|搬|下班|忙完|看完|回来|睡醒|起|做完|算完|出门|到家)",
    r"我(待会|一会儿|等下|等会儿|晚点|今晚|明天|后天|周末).{0,4}(去|吃|喝|买|出门|下楼|上班|加班|晒|睡|逛|做|试|点|整)",
    r"我(这会儿|现在|这边).{0,4}(忙得|正在吃|正吃|在吃饭|在公司|在外面|在路上|在厨房|在阳台|快下班|刚下班)",
    r"我(家|家里|屋里|楼下|公司|老板|领导|同事|那台|那盆|那只猫|那只狗)",
    r"我(在学|也在学|正在学|天天|每天都).{0,4}(做饭|做菜|健身|跑步|上班|加班|写代码|写爬虫|刷剧)",
    r"下次(我也|咱俩|一起去|我请你|我带你|我去试)",
]
_FAKE_LIFE_RE = re.compile("|".join(FAKE_LIFE_PATTERNS))


def has_fake_life_hallucination(text):
    t = text or ""
    m = _FAKE_LIFE_RE.search(t)
    return m.group(0) if m else None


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


def _four_grams(text):
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text or "").lower()
    if len(s) < 4:
        return {s} if s else set()
    return {s[i : i + 4] for i in range(len(s) - 3)}


def _is_echo(cand, hist, speaker, thresh=0.50):
    cg = _four_grams(cand)
    if not cg:
        return True
    recent = hist[-8:]
    targets = [hist[-1][1]] if hist else []
    targets += [m for r, m in recent if r == speaker]
    for t in targets:
        tg = _four_grams(t)
        if tg and len(cg & tg) / max(1, len(cg)) >= thresh:
            return True
    return False


def gen_b_grounded(provider, hist, bucket, rnd, rng):
    tier, tier_desc, max_tok = _pick_tier(rng, LENGTH_TIERS_B)
    act = _wc(rng, B_OPENING_ACTS[bucket]) if rnd <= 1 else _wc(rng, B_FOLLOWUP_ACTS)
    mood = _wc(rng, B_MOODS)
    tone = _wc(rng, B_TONES)
    convo = "\n".join(("A：" if r == "A" else "B：") + m for r, m in hist[-10:])
    fake_hits = []
    last_txt = ""
    for att in range(3):
        extra_warn = (
            f"\n（注意：刚才那句编造了自己的真实生活或经历“{fake_hits[-1]}”，绝对不要编造自己吃过、去过、打算做某事或有老板/家里/宠物。）"
            if fake_hits else ""
        )
        prompt = (
            "下面是一段聊天记录。A 是有真实日常生活的普通人，会讲自己的经历、吃饭、上班、出门或扔难题。\n"
            "B 是只在线上陪 A 聊天的搭子（小模型）：B 没有真实身体，不会吃饭睡觉出门上班，没有过往生活经历、没有老板同事、没有线下计划；"
            "但 B 绝不是冷冰冰的客服或AI助手——说话轻松自然、有情绪温度、会站队吐槽、会好奇追问 A 的细节、会用想象/打趣接话，不会就直说不知道。"
            f"{extra_warn}\n"
            f"- 这句方向：{act['instruction']}\n"
            f"- 长度节奏：{tier_desc}\n"
            f"- 状态：{mood['zh']}\n"
            f"- 口吻：{tone['zh']}\n"
            "严禁编造 B 自己“刚才吃了/昨天做了/下次我也去/我老板/我家”之类的真实生活；不用 markdown。\n"
            "只输出 B 发出的消息，不要加引号、不要写“B：”、不要续写 A。\n\n"
            f"{convo}\nB："
        )
        res = provider.chat(
            [{"role": "user", "content": prompt}],
            max_tokens=max_tok,
            temperature=min(1.02, 0.85 + 0.06 * att),
            use_cache=False,
        )
        if res["error"]:
            return "", f"{act['id']}|{tier}", att, fake_hits, res["error"]
        txt = clean_script_reply(res["text"])
        last_txt = txt
        hit = has_fake_life_hallucination(txt)
        if hit:
            fake_hits.append(hit)
            continue
        if txt and not _is_echo(txt, hist, "B") and not has_assistant_smell(txt):
            return txt, f"{act['id']}|{tier}", att, fake_hits, None
    return last_txt, f"{act['id']}|{tier}", 3, fake_hits, "retry_exhausted"


def gen_a_free(provider, hist, rng):
    tier, tier_desc, max_tok = _pick_tier(rng, LENGTH_TIERS_A)
    modes = list(A_POOL["_meta"]["mode_weights"].keys())
    weights = list(A_POOL["_meta"]["mode_weights"].values())
    mode = rng.choices(modes, weights=weights, k=1)[0]
    act = _wc(rng, A_POOL["modes"][mode])
    mood = _wc(rng, A_POOL["dimensions"]["a_mood"])
    tone = _wc(rng, A_POOL["dimensions"]["a_tone"])
    convo = "\n".join(("A：" if r == "A" else "B：") + m for r, m in hist[-10:])
    prompt = (
        "下面是两个对象的微信聊天记录，请你替有真实生活的普通人 A 发下一条消息。\n"
        "A 可以自然聊自己的日常、吃饭、上班、情绪吐槽、玩笑或随便问点问题；先接住 B 上一句，换话头时自然过渡。\n"
        f"- 这句方向：{act['instruction']}\n"
        f"- 长度节奏：{tier_desc}\n"
        f"- 心情：{mood['zh']}\n"
        f"- 口吻：{tone['zh']}\n"
        "不用 markdown，不要复读上一句。只输出 A 发出的消息，不要加引号或“A：”。\n\n"
        f"{convo}\nA："
    )
    res = provider.chat([{"role": "user", "content": prompt}], max_tokens=max_tok, temperature=0.92, use_cache=False)
    if res["error"]:
        return "", res["error"]
    return clean_script_reply(res["text"]), None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--interval", type=float, default=1.8)
    ap.add_argument("--seed", type=int, default=2031)
    args = ap.parse_args()

    qwen = OpenAICompatProvider(
        model="Qwen/Qwen3-8B",
        timeout=30, retries=5, backoff_base=2.0, backoff_cap=25.0,
        max_concurrency=1, min_interval_s=args.interval,
    )
    glm = OpenAICompatProvider(
        model="THUDM/GLM-4-9B-0414",
        timeout=30, retries=5, backoff_base=2.0, backoff_cap=25.0,
        max_concurrency=1, min_interval_s=args.interval,
    )
    items = {r["id"]: r for r in (json.loads(l) for l in open(os.path.join(HERE, "test_set.jsonl"), encoding="utf-8") if l.strip())}
    # 3 representative seeds (very low total call count: ~33 calls)
    cases = [
        ("math_01", "math_hard", qwen, glm),
        ("vent_01", "vent_emotion", glm, qwen),
        ("task_01", "complex_task", qwen, glm),
    ]
    rng = random.Random(args.seed)
    t0 = time.time()
    lines = [
        "# v5 保守零幻觉（无实体聊天搭子 B × 自由人类 A）小量实测",
        f"- 节流：`max_concurrency=1, min_interval_s={args.interval}s`（低 RPM 友好）",
        "",
    ]
    total_b, fake_intercepts, final_fakes, smell = 0, 0, 0, 0
    for cid, bucket, pa, pb in cases:
        seed = items[cid]
        hist = [("A", seed["text"])]
        lines.append(f"## `{cid}` ({bucket}, A=`{pa.model}` / B=`{pb.model}`)")
        lines.append(f"- **A1** [seed]: {seed['text']}")
        for r in range(1, args.rounds + 1):
            b_txt, b_tag, br, hits, err = gen_b_grounded(pb, hist, bucket, r, rng)
            total_b += 1
            fake_intercepts += len(hits)
            if has_fake_life_hallucination(b_txt):
                final_fakes += 1
            if has_assistant_smell(b_txt):
                smell += 1
            hist.append(("B", b_txt))
            htag = f" 拦假生活={hits}" if hits else ""
            etag = f" err={err}" if err else ""
            lines.append(f"- **B{r}** [{b_tag} r={br}{htag}{etag}] ({len(b_txt)}字): {b_txt}")
            print(f"[{cid} B{r}] ({pb.model.split('/')[-1]}) {len(b_txt)}字{htag}{etag}: {b_txt}", flush=True)
            if r < args.rounds:
                a_txt, a_err = gen_a_free(pa, hist, rng)
                hist.append(("A", a_txt))
                lines.append(f"- **A{r + 1}**: {a_txt}")
                print(f"[{cid} A{r+1}] ({pa.model.split('/')[-1]}) {len(a_txt)}字: {a_txt}", flush=True)
        lines.append("")

    summary = (
        f"- 完成耗时：{time.time() - t0:.1f}s | B 回复：`{total_b}` | "
        f"假生活拦截重试：`{fake_intercepts}` 次 | 最终残余假生活：`{final_fakes}/{total_b}` | "
        f"助手味：`{smell}/{total_b}`"
    )
    lines.insert(2, summary)
    out_dir = os.path.join(HERE, "runs", "round12_v5_grounded")
    os.makedirs(out_dir, exist_ok=True)
    out_md = os.path.join(out_dir, "dialogues.md")
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\n" + summary)
    print(f"Qwen stats: {qwen.stats} | GLM stats: {glm.stats}")
    print(f"Saved -> {out_md}")


if __name__ == "__main__":
    main()
