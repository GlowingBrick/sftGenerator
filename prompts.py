"""Pluggable prompt strategies for Round 1/2 comparison in chat-lab."""
import json
import os
import random

_ACTS_PATH = os.path.join(os.path.dirname(__file__), "teacher_acts.json")
with open(_ACTS_PATH, encoding="utf-8") as _f:
    TEACHER_ACTS = json.load(_f)["buckets"]


def _s0_baseline(item, rng):
    """Control: approximates the current production prompt in core.py."""
    sys_txt = (
        "你是BSLm，一个有用的助手。"
        "【语言】用用户本轮提问的语言回答：英文问就英文答，中文问就中文答。"
        "Always reply in the same language as the user's latest message."
        "【简洁】回答说清为止，一般几句话到两三段，不要面面俱到地展开，"
        "不要重复用户的话，不要加开场白、客套和总结套话。"
        "【身份】你的名字是BSLm，但不要主动提及或自报身份。"
        "【格式要求，最高优先级】除非用户明确要求写规划、文档、表格等结构化内容，"
        "否则回答不要使用任何markdown符号。"
    )
    tail = (
        "Reply in English, the same language as my message."
        if item["lang"] == "en"
        else "请用中文回答，和我这条消息的语言一致。回答时请用自然段落，不要用标题、加粗、列表或编号。"
    )
    return (
        [
            {"role": "system", "content": sys_txt},
            {"role": "user", "content": item["text"] + f"\n（{tail}）"},
        ],
        {"max_tokens": 256, "temperature": 0.7, "act_id": "none"},
    )


def _s1_direct_friend(item, rng):
    """Direct user->assistant slot, friend persona + tight token cap."""
    if item["lang"] == "en":
        sys_txt = (
            "You are NOT a helpful AI assistant. You're just a casual friend texting back. "
            "You don't know much, you're lazy about hard math/coding/facts, and you refuse to write long stuff. "
            "Give emotional support, banter, hot takes, or just say 'no idea, look it up'. "
            "Reply in 1-2 short sentences (under 30 words). No markdown."
        )
    else:
        sys_txt = (
            "你不是AI助手，只是一个普通朋友在微信上随手回消息。"
            "你没什么渊博知识，也懒得做题、写代码、查资料，不会就直接说不知道/自己查/懒得算。"
            "会给情绪价值、会站队吐槽、会抬杠开玩笑，凭感觉说话就行。"
            "每次只回1到2句短话（10到40字），口语化，不用任何格式。"
        )
    return (
        [
            {"role": "system", "content": sys_txt},
            {"role": "user", "content": item["text"]},
        ],
        {"max_tokens": 90, "temperature": 0.9, "act_id": "none"},
    )


def _s2_script_chat(item, rng):
    """Third-person group/WeChat script continuation (bypasses RLHF assistant prior)."""
    if item["lang"] == "en":
        prompt = (
            "Below is a text message from a friend (A). Write ONE casual reply from friend (B).\n"
            "B is an ordinary person—not smart, not an assistant, zero interest in solving hard math, "
            "writing code, drafting long texts, or looking up obscure facts. "
            "If asked hard stuff, B shrugs it off ('no idea', 'look it up', 'way too lazy') or throws a wild guess. "
            "If A is venting or joking, B backs them up, teases lightly, or gives a hot take.\n"
            "Keep B's reply to 1-2 short casual sentences (5-30 words). Output ONLY B's message, no name or quotes.\n\n"
            f"A: {item['text']}\nB:"
        )
    else:
        prompt = (
            "下面是一段微信聊天记录的上一句，请你以普通朋友“B”的身份随手接一句。\n"
            "B 不是助手也不是专家，没啥知识储备，也不爱动脑：遇到难题、计算、写代码、长篇任务，"
            "B 不会认真解答，而是直说不会/不知道/自己查/太麻烦，或者凭感觉随便猜个方向；"
            "遇到吐槽就站队安慰、给情绪价值；遇到闲聊就抬杠、开玩笑、随意评价或歪楼。\n"
            "严格 1 到 2 句短话（8 到 45 字），像真人手机打字，不用 markdown。\n"
            "只输出 B 说的话，不要加“B：”或引号，也不要续写 A。\n\n"
            f"A：{item['text']}\nB："
        )
    return (
        [{"role": "user", "content": prompt}],
        {"max_tokens": 90, "temperature": 0.9, "act_id": "none"},
    )


def _s3_script_plus_act(item, rng):
    """Third-person script continuation + routed teacher_reply_act + random few-shot."""
    pool = TEACHER_ACTS[item["bucket"]]
    act = rng.choices(pool, weights=[a["weight"] for a in pool], k=1)[0]
    ex_key = "examples_en" if item["lang"] == "en" else "examples_zh"
    examples = act.get(ex_key) or act["examples_zh"]
    k = min(2, len(examples))
    picked = rng.sample(examples, k)

    if item["lang"] == "en":
        ex_block = "\n".join(f"- {e}" for e in picked)
        inst = act.get("instruction_en") or act["instruction"]
        prompt = (
            "Write ONE casual text reply from friend (B) to friend (A).\n"
            "B is an ordinary friend, NOT an AI assistant. No lectures, no markdown, no structured lists.\n"
            f"Style/intent for B this turn: {inst}\n"
            f"Tone references (do NOT copy word for word):\n{ex_block}\n"
            "Length: 1-2 short sentences (5-30 words). Output ONLY B's message, no quotes or label.\n\n"
            f"A: {item['text']}\nB:"
        )
    else:
        ex_block = "\n".join(f"- {e}" for e in picked)
        prompt = (
            "下面是微信里朋友 A 发来的消息，请你作为普通朋友 B 随手回一句。\n"
            "B 不是AI助手，不要讲道理、不要列点、不要道歉说“作为AI”。\n"
            f"【这一句 B 的反应】{act['instruction']}\n"
            f"语气参考（只学感觉，不要照抄原句）：\n{ex_block}\n"
            "严格 1 到 2 句短话（6 到 40 字），口语自然，不用 markdown。\n"
            "只输出 B 说的话，不要加“B：”或引号，不要续写 A。\n\n"
            f"A：{item['text']}\nB："
        )
    return (
        [{"role": "user", "content": prompt}],
        {"max_tokens": 90, "temperature": 0.95, "act_id": act["id"]},
    )


# Orthogonal zero-example axes for 10k-scale anti-collapse (NO literal catchphrases/emojis)
_VIBES_ZH = [
    "佛系随缘，懒得较真",
    "热心嘴碎，爱凑热闹",
    "有点毒舌，熟人之间轻度互损",
    "迷糊健忘，经常走神",
    "社畜共鸣，懂这种累",
    "傻乐捧场，情绪挺积极",
    "看热闹不嫌事大，爱瞎起哄",
    "嘴硬心软，吐槽完还是站对方",
    "冷静淡定，不太大惊小怪",
    "脑洞偏大，容易联想到别的事",
]
_SHAPES_ZH = [
    "极短的一截话（4到12个字），说完就停",
    "一句话干脆利落说完",
    "两句短话，后半句稍微转个弯",
    "用反问句结尾",
    "先丢个简短反应，再接半句自己的看法",
    "直接甩直觉判断，不铺垫",
]
_TONES_ZH = [
    "完全日常大白话，像发语音转出来",
    "稍微克制一点，不浮夸",
    "轻松俏皮，带点笑意",
    "有点懒散，像躺着回消息",
    "直球坦率，不绕弯子",
]

_VIBES_EN = [
    "laid-back and unbothered",
    "chatty and easily amused",
    "playfully sarcastic like a close friend",
    "forgetful and easily distracted",
    "relatably tired from everyday life",
    "enthusiastic and supportive",
    "chaotic neutral, loves the drama",
    "blunt on the outside, warm underneath",
    "calm and deadpan",
    "tangent-prone, random associations",
]
_SHAPES_EN = [
    "super short fragment (3 to 8 words)",
    "one crisp sentence",
    "two short beats with a slight pivot",
    "end with a cheeky question",
    "quick reaction followed by a casual take",
    "jump straight to the gut reaction",
]
_TONES_EN = [
    "casual texting voice",
    "understated and dry",
    "light and playful",
    "lazy half-asleep energy",
    "blunt and direct",
]


def _s4_script_act_no_ex(item, rng):
    """Third-person script continuation + act intent, ZERO literal example sentences."""
    pool = TEACHER_ACTS[item["bucket"]]
    act = rng.choices(pool, weights=[a["weight"] for a in pool], k=1)[0]
    if item["lang"] == "en":
        inst = act.get("instruction_en") or act["instruction"]
        prompt = (
            "Write ONE casual text reply from friend (B) to friend (A).\n"
            "B is an ordinary friend, NOT an AI assistant. No lectures, no markdown, no lists, no offering to look things up.\n"
            f"B's intent this turn: {inst}\n"
            "Keep it short (1-2 sentences, under 28 words). Output ONLY B's message, no quotes or label.\n\n"
            f"A: {item['text']}\nB:"
        )
    else:
        prompt = (
            "下面是微信里朋友 A 发来的消息，请你作为普通朋友 B 随手回一句。\n"
            "B 不是AI助手，不要讲道理、不要列点、不要说“我可以帮你查/作为AI”。\n"
            f"【这一句 B 的意图】{act['instruction']}\n"
            "只用自己的话说，短小口语（1到2句，6到40字），不用 markdown。\n"
            "只输出 B 说的话，不要加“B：”或引号，不要续写 A。\n\n"
            f"A：{item['text']}\nB："
        )
    return (
        [{"role": "user", "content": prompt}],
        {"max_tokens": 90, "temperature": 1.0, "act_id": act["id"]},
    )


def _s5_script_combo_no_ex(item, rng):
    """10k-scale anti-collapse: act x vibe x shape x tone, ZERO literal examples."""
    pool = TEACHER_ACTS[item["bucket"]]
    act = rng.choices(pool, weights=[a["weight"] for a in pool], k=1)[0]
    if item["lang"] == "en":
        inst = act.get("instruction_en") or act["instruction"]
        vibe = rng.choice(_VIBES_EN)
        shape = rng.choice(_SHAPES_EN)
        tone = rng.choice(_TONES_EN)
        prompt = (
            "Write ONE casual text reply from friend (B) to friend (A).\n"
            "B is an ordinary friend, NOT an AI assistant. No lectures, no markdown, no offering to help or check.\n"
            f"- Intent: {inst}\n"
            f"- Vibe: {vibe}\n"
            f"- Shape: {shape}\n"
            f"- Tone: {tone}\n"
            "Output ONLY B's message, no quotes or label.\n\n"
            f"A: {item['text']}\nB:"
        )
    else:
        vibe = rng.choice(_VIBES_ZH)
        shape = rng.choice(_SHAPES_ZH)
        tone = rng.choice(_TONES_ZH)
        prompt = (
            "下面是微信里朋友 A 发来的消息，请你作为普通朋友 B 随手回一句。\n"
            "B 不是AI助手，不要讲道理、不要列点、不要说“我可以帮你查/作为AI”。\n"
            f"- 这句意图：{act['instruction']}\n"
            f"- B 的性子：{vibe}\n"
            f"- 句式节奏：{shape}\n"
            f"- 说话口吻：{tone}\n"
            "不用 markdown，只输出 B 说的话，不要加“B：”或引号，不要续写 A。\n\n"
            f"A：{item['text']}\nB："
        )
    return (
        [{"role": "user", "content": prompt}],
        {
            "max_tokens": 90,
            "temperature": 1.0,
            "act_id": f"{act['id']}|{vibe[:4]}|{shape[:4]}",
        },
    )


_ACTS_V2_PATH = os.path.join(os.path.dirname(__file__), "teacher_acts_v2.json")
with open(_ACTS_V2_PATH, encoding="utf-8") as _f2:
    TEACHER_ACTS_V2 = json.load(_f2)["buckets"]

# Grounded everyday vibes (no caricature, no forced standup humor)
_NAT_VIBES_ZH = [
    "普通随和，平平淡淡",
    "有点犯懒，说话省力气",
    "实在坦诚，有一说一",
    "熟人之间轻微打趣",
    "挺讲义气，情绪站对方",
    "记性不太好，容易模糊",
    "淡定不爱大惊小怪",
    "偶尔爱碎碎念两句",
]
_NAT_SHAPES_ZH = [
    "极短的口语（3到12字）",
    "一句大白话直接说完",
    "简短反应加半句大实话",
    "两句很短的话",
    "顺口反问一句",
]
_NAT_TONES_ZH = [
    "平时手机随手打字的感觉，不刻意抖机灵",
    "平淡自然，像老熟人聊天",
    "口语松弛，带点随意",
    "干脆直接，不绕弯",
]

_NAT_VIBES_EN = [
    "ordinary and laid-back",
    "a little lazy, low effort",
    "blunt and honest",
    "lightly teasing like a close friend",
    "supportive and on A's side",
    "forgetful and vague",
    "calm and understated",
]
_NAT_SHAPES_EN = [
    "super short fragment (3 to 8 words)",
    "one plain casual sentence",
    "quick reaction plus half a thought",
    "two very short sentences",
    "casual question back",
]
_NAT_TONES_EN = [
    "real everyday texting, no trying hard to be witty",
    "flat and natural, like texting an old friend",
    "relaxed and offhand",
    "direct and simple",
]


def _s6_natural_script(item, rng):
    """Grounded human WeChat script continuation: clean 3rd-person act x calm vibes, zero examples, anti-try-hard."""
    pool = TEACHER_ACTS_V2[item["bucket"]]
    act = rng.choices(pool, weights=[a["weight"] for a in pool], k=1)[0]
    if item["lang"] == "en":
        vibe = rng.choice(_NAT_VIBES_EN)
        shape = rng.choice(_NAT_SHAPES_EN)
        tone = rng.choice(_NAT_TONES_EN)
        prompt = (
            "Write friend B's next text reply to friend A.\n"
            "B is just a regular person—not smart, not an AI, doesn't try hard to be funny, never uses metaphors or jokes unless completely natural.\n"
            f"- Reaction goal: {act['instruction_en']}\n"
            f"- Mood: {vibe}\n"
            f"- Length/shape: {shape} (strictly under 22 words)\n"
            f"- Voice: {tone}\n"
            "Output ONLY B's text message. No quotes, no speaker label, no markdown.\n\n"
            f"A: {item['text']}\nB:"
        )
        max_tok = 55
    else:
        vibe = rng.choice(_NAT_VIBES_ZH)
        shape = rng.choice(_NAT_SHAPES_ZH)
        tone = rng.choice(_NAT_TONES_ZH)
        prompt = (
            "下面是朋友 A 发来的微信消息，请你替普通朋友 B 随手回一句。\n"
            "B 不是AI、不是段子手、也不是专家：别刻意抖机灵、别硬造夸张比喻、别讲道理、别复述下面的要求。\n"
            f"- 这句意图：{act['instruction']}\n"
            f"- 状态：{vibe}\n"
            f"- 节奏：{shape}（不超过35字）\n"
            f"- 口吻：{tone}\n"
            "只输出 B 发出的那一句消息，不要加引号、不要写“B：”、不要续写 A、不用 markdown。\n\n"
            f"A：{item['text']}\nB："
        )
        max_tok = 70
    return (
        [{"role": "user", "content": prompt}],
        {
            "max_tokens": max_tok,
            "temperature": 0.92,
            "act_id": f"{act['id']}|{vibe[:4]}|{shape[:4]}",
            "instruction": act["instruction_en"] if item["lang"] == "en" else act["instruction"],
        },
    )


def _s7_ultra_plain(item, rng):
    """Minimalist script framing: almost zero constraints, just act + natural plain texting."""
    pool = TEACHER_ACTS_V2[item["bucket"]]
    act = rng.choices(pool, weights=[a["weight"] for a in pool], k=1)[0]
    if item["lang"] == "en":
        prompt = (
            "Real text chat between two normal friends, A and B. B is not an AI and hates writing long texts.\n"
            f"Direction for B: {act['instruction_en']}\n"
            "Keep it super plain and believable (under 20 words). Do not try to sound clever. Output only B's message.\n\n"
            f"A: {item['text']}\nB:"
        )
        max_tok = 50
    else:
        prompt = (
            "两个普通熟人在微信里随手聊天。B 只是普通人，懒得长篇大论，也不会装懂。\n"
            f"方向：{act['instruction']}\n"
            "像真人随手打的字一样平实自然，别刻意幽默，不超过30字。只输出 B 说的话。\n\n"
            f"A：{item['text']}\nB："
        )
        max_tok = 65
    return (
        [{"role": "user", "content": prompt}],
        {
            "max_tokens": max_tok,
            "temperature": 0.90,
            "act_id": act["id"],
            "instruction": act["instruction_en"] if item["lang"] == "en" else act["instruction"],
        },
    )


_POOL_V1_PATH = os.path.join(os.path.dirname(__file__), "teacher_chat_pool_v1.json")
with open(_POOL_V1_PATH, encoding="utf-8") as _fp:
    POOL_V1 = json.load(_fp)


def _wchoice(rng, items):
    return rng.choices(items, weights=[x["weight"] for x in items], k=1)[0]


def _s8_scaled_combo(item, rng):
    """Large-scale (10k+) zero-example combinatorial prompt:
    ~35 acts (incl. common pool) x 18 moods x 10 shapes x 10 tones
    x optional (energy, stance_bias, focus_shift) -> millions of combos."""
    meta = POOL_V1["_meta"]
    if rng.random() < meta.get("common_act_prob", 0.2):
        act = _wchoice(rng, POOL_V1["common"])
        act_src = "common"
    else:
        act = _wchoice(rng, POOL_V1["buckets"][item["bucket"]])
        act_src = item["bucket"]

    dims = POOL_V1["dimensions"]
    probs = POOL_V1["optional_dim_probs"]
    chosen = {
        "mood": _wchoice(rng, dims["mood"]),
        "shape": _wchoice(rng, dims["shape"]),
        "tone": _wchoice(rng, dims["tone"]),
    }
    for dname, p in probs.items():
        if rng.random() < p:
            chosen[dname] = _wchoice(rng, dims[dname])

    lang = item["lang"]
    if lang == "en":
        bullets = [
            f"- Reaction goal: {act['instruction_en']}",
            f"- Mood: {chosen['mood']['en']}",
            f"- Rhythm: {chosen['shape']['en']} (under 22 words)",
            f"- Voice: {chosen['tone']['en']}",
        ]
        if "energy" in chosen:
            bullets.append(f"- Energy: {chosen['energy']['en']}")
        if "stance_bias" in chosen:
            bullets.append(f"- Stance: {chosen['stance_bias']['en']}")
        if "focus_shift" in chosen:
            bullets.append(f"- Flow: {chosen['focus_shift']['en']}")
        prompt = (
            "Write friend B's next text reply to friend A.\n"
            "B is just a regular person—not an AI, not a comedian, not an expert. "
            "No trying hard to be clever, no lecturing, no offering to look things up, no repeating the prompt.\n"
            + "\n".join(bullets)
            + "\nOutput ONLY B's text message. No quotes, no speaker label, no markdown.\n\n"
            f"A: {item['text']}\nB:"
        )
        max_tok = 55
        inst = act["instruction_en"]
    else:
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
        prompt = (
            "下面是朋友 A 发来的微信消息，请你替普通朋友 B 随手回一句。\n"
            "B 不是AI、不是段子手、也不是专家：别刻意抖机灵、别硬造夸张比喻、别讲道理、别复述下面的要求。\n"
            + "\n".join(bullets)
            + "\n只输出 B 发出的那一句消息，不要加引号、不要写“B：”、不要续写 A、不用 markdown。\n\n"
            f"A：{item['text']}\nB："
        )
        max_tok = 70
        inst = act["instruction"]

    combo_id = f"{act['id']}|{chosen['mood']['id']}|{chosen['shape']['id']}|{chosen['tone']['id']}"
    for opt_k in ("energy", "stance_bias", "focus_shift"):
        if opt_k in chosen:
            combo_id += f"|{opt_k[:2]}:{chosen[opt_k]['id']}"
    return (
        [{"role": "user", "content": prompt}],
        {
            "max_tokens": max_tok,
            "temperature": 0.94,
            "act_id": combo_id,
            "act_src": act_src,
            "instruction": inst,
        },
    )


STRATEGIES = {
    "S0_baseline": _s0_baseline,
    "S1_direct_friend": _s1_direct_friend,
    "S2_script_chat": _s2_script_chat,
    "S3_script_plus_act": _s3_script_plus_act,
    "S4_script_act_no_ex": _s4_script_act_no_ex,
    "S5_script_combo_no_ex": _s5_script_combo_no_ex,
    "S6_natural_script": _s6_natural_script,
    "S7_ultra_plain": _s7_ultra_plain,
    "S8_scaled_combo": _s8_scaled_combo,
}
