"""Bubble-free, event-driven multi-turn distillation pipeline.

- Uses a single ready queue + ThreadPoolExecutor + non-blocking MultiTokenScheduler
  so one slow or rate-limited provider NEVER blocks other dialogues.
- Bakes in v4 chat quality guards:
    * probabilistic length tiers (short 30% / medium 45% / fuller 25%)
    * anchor fade-out after round 2
    * progression acts from round 3+ (prevents wheel-spinning)
    * windowed echo check (last 6 turns)
    * cooldown-protected topic-loop watchdog (window=8, min_hits=4, cooldown=2)
    * cross-language stray glitch filter + multi-line A-echo trim
- Incremental JSONL checkpointing with fsync + automatic resume by seed id.
"""
import collections
import heapq
import json
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from engine.endpoint import EndpointError
from engine.scheduler import MultiTokenScheduler
from metrics import has_assistant_smell
from provider import clean_script_reply

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A_POOL = json.load(open(os.path.join(HERE, "user_chat_pool_v1.json"), encoding="utf-8"))
B_POOL = json.load(open(os.path.join(HERE, "teacher_chat_pool_v1.json"), encoding="utf-8"))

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
PROGRESSION_ACTS_B = [
    {"id": "b.fu.ask_user_detail", "weight": 26, "instruction": "B 对 A 刚才说的事表示有兴趣，顺口追问一个具体好玩的小细节，让 A 继续讲。"},
    {"id": "b.fu.empathy_react", "weight": 24, "instruction": "B 专注回应 A 的情绪或处境，给足理解、安慰或一起吐槽的情绪价值。"},
    {"id": "b.fu.banter_back", "weight": 18, "instruction": "B 轻松抬一句杠或打趣一句，保持熟人感，不编自己遭遇。"},
    {"id": "b.fu.cloud_vibe", "weight": 14, "instruction": "B 用纯想象/替 A 感受的方式接话（听着就很香、隔着屏幕替你解压/羡慕），明确不编自己也在做。"},
    {"id": "b.fu.honest_take", "weight": 10, "instruction": "B 干脆表达一个实在的直觉看法或站队表态，不讲大道理。"},
    {"id": "b.fu.pass_ball", "weight": 8, "instruction": "B 简单接住 A 的话，顺势问问 A 接下来打算怎么安排或休息，不给自己编任何计划。"},
]
PIVOT_ACT_B = {
    "id": "watchdog.subtopic_pivot",
    "instruction": "前面已经围绕同一件事聊了好几句了。B 先用半句接住 A 的话，然后把关注点轻轻转到 A 当下的心情、想法或接下来的打算，不要再重复刚才那个梗，也不要编造 B 自己的线下事件。",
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

_FAKE_LIFE_RE = re.compile(
    "|".join([
        r"我(刚才|刚刚|刚才也|昨天|昨晚|前天|前两天|上次|上回|最近也|平时也|曾经|以前也).{0,6}(吃|喝|买|去|洗|搬|看|算|试|做|写|下班|忙完|熬夜|睡|摔|摔坏|丢|改|请假|加班|晒|逛|玩|跑|装|修|拆|删)",
        r"(刚才|昨天|昨晚|前天|前两天|上次|上回)我.{0,4}(吃|喝|买|去|洗|搬|看|算|试|做|写|下班|忙完|熬夜|睡|摔|丢|改|请假|加班|晒|逛|玩|跑|装|修|拆|删)",
        r"我(刚|刚刚)(吃|喝|买|洗|搬|下班|忙完|看完|回来|睡醒|起|做完|算完|出门|到家|装完|修好)",
        r"我(待会|一会儿|等下|等会儿|晚点|今晚|明天|后天|周末).{0,4}(去|吃|喝|买|出门|下楼|上班|加班|晒|睡|逛|做|试|点|整)",
        r"我(这会儿|现在|这边).{0,4}(忙得|正在吃|正吃|在吃饭|在公司|在外面|在路上|在厨房|在阳台|快下班|刚下班)",
        r"我(家|家里|屋里|楼下|公司|老板|领导|同事|那台|那盆|那只猫|那只狗)",
        r"我(在学|也在学|正在学|天天|每天都).{0,4}(做饭|做菜|健身|跑步|上班|加班|写代码|写爬虫|刷剧)",
        r"下次(我也|咱俩|一起去|我请你|我带你|我去试)",
    ])
)


def has_fake_life_hallucination(text):
    m = _FAKE_LIFE_RE.search(text or "")
    return m.group(0) if m else None


_B_BANNED_ACT_IDS = {"chat.everyday_associate", "know.topic_tangent", "math.relatable_trauma"}
_B_BANNED_FOCUS_IDS = {"grab_one_word", "self_tiny", "everyday_drift"}
_B_SAFE_ENERGY_IDS = {"normal", "low_battery", "mild_up"}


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
    return {
        s[i : i + 2]
        for i in range(max(0, len(s) - 1))
        if s[i : i + 2] not in _STOP_BIGRAMS
    }


def detect_topic_loop(hist, window=8, min_hits=4):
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


def is_echo_windowed(cand, hist, speaker, window_turns=6, thresh=0.50):
    cg = _four_grams(cand)
    if not cg:
        return True
    recent = hist[-window_turns * 2 :]
    targets = [hist[-1][1]] if hist else []
    targets += [msg for r, msg in recent if r == speaker]
    for t in targets:
        tg = _four_grams(t)
        if tg and len(cg & tg) / max(1, len(cg)) >= thresh:
            return True
    return False


def has_zh_glitch(text):
    if not text:
        return True
    if len(re.findall(r"[\u4e00-\u9fff]", text)) < 4:
        return False
    return bool(_EN_GLITCH_RE.search(text))


def build_turn_prompt(state, speaker, rng):
    """Build (messages, max_tokens, temperature, meta) for the dialogue's next turn."""
    hist = state["hist"]
    rnd = state["cur_round"]
    allow_pivot = (rnd - state["last_pivot_r"]) >= 2
    loop_word = detect_topic_loop(hist) if allow_pivot else None

    if speaker == "B":
        tier, tier_desc, max_tok = _pick_tier(rng, LENGTH_TIERS_B_ZH)
        dims = B_POOL["dimensions"]
        probs = B_POOL["optional_dim_probs"]
        bg_line = f"（背景参考，开场聊的是：{state['anchor']}）\n" if rnd <= 2 else ""
        if loop_word:
            act, act_tag = PIVOT_ACT_B, f"loop_pivot({loop_word})"
        elif rnd <= 2:
            if rng.random() < B_POOL["_meta"].get("common_act_prob", 0.2):
                act = _wc(rng, B_POOL["common"])
            else:
                safe_bucket = [a for a in B_POOL["buckets"][state["bucket"]] if a["id"] not in _B_BANNED_ACT_IDS]
                act = _wc(rng, safe_bucket or B_POOL["buckets"][state["bucket"]])
            act_tag = act["id"]
        else:
            if rng.random() < 0.80:
                act = _wc(rng, PROGRESSION_ACTS_B)
            else:
                act = _wc(rng, B_POOL["common"])
            act_tag = act["id"]
        mood = state["b_mood"] if rng.random() < 0.7 else _wc(rng, dims["mood"])
        tone = _wc(rng, dims["tone"])
        bullets = [
            f"- 这句意图：{act['instruction']}",
            f"- 长度节奏：{tier_desc}",
            f"- 状态：{mood['zh']}",
            f"- 口吻：{tone['zh']}",
        ]
        if "energy" in dims and rng.random() < 0.35:
            safe_en = [x for x in dims["energy"] if x["id"] in _B_SAFE_ENERGY_IDS]
            if safe_en:
                bullets.append(f"- 精力：{_wc(rng, safe_en)['zh']}")
        if "stance_bias" in dims and rng.random() < probs.get("stance_bias", 0.45):
            bullets.append(f"- 倾向：{_wc(rng, dims['stance_bias'])['zh']}")
        if "focus_shift" in dims and rng.random() < 0.30 and not loop_word:
            safe_fs = [x for x in dims["focus_shift"] if x["id"] not in _B_BANNED_FOCUS_IDS]
            if safe_fs:
                bullets.append(f"- 话头：{_wc(rng, safe_fs)['zh']}")
        convo = "\n".join(("A：" if r == "A" else "B：") + m for r, m in hist[-10:])
        prompt = (
            "下面是一段聊天记录。A 是有真实生活的普通人，会讲自己的经历、吃饭、上班、出门或扔难题。\n"
            "B 是只在线上陪 A 聊天的搭子（小模型）：B 没有真实身体，不会吃饭睡觉出门上班，没有过往经历、没有老板同事、没有线下计划；"
            "但 B 不是冷冰冰的客服或AI助手——有情绪温度、会站队吐槽、会抬杠打趣、会好奇追问 A 的细节，不会就直说不知道。\n"
            + bg_line
            + "要求：接住 A 上一句在干什么（问句先答一句或反问，吐槽先接情绪，玩笑接梗，陈述表个态或追问）；"
            "严禁编造对话外的 B 个人事件（如刚才吃了/昨天做了/下次我也去/我老板/我家/我宠物）；不用 markdown。\n"
            + "\n".join(bullets)
            + "\n只输出 B 发出的消息，不要加引号、不要写“B：”、不要续写 A。\n\n"
            + f"{convo}\nB："
        )
        temp = min(1.04, 0.86 + 0.06 * state["quality_att"])
        return ([{"role": "user", "content": prompt}], max_tok, temp,
                {"tag": f"{act_tag}|{tier}", "is_pivot": bool(loop_word)})

    # speaker == "A"
    tier, tier_desc, max_tok = _pick_tier(rng, LENGTH_TIERS_A_ZH)
    dims = A_POOL["dimensions"]
    if loop_word:
        act, act_tag = PIVOT_ACT_A, f"loop_pivot({loop_word})"
    else:
        modes = list(A_POOL["_meta"]["mode_weights"].keys())
        weights = list(A_POOL["_meta"]["mode_weights"].values())
        mode = rng.choices(modes, weights=weights, k=1)[0]
        act = _wc(rng, A_POOL["modes"][mode])
        act_tag = f"{mode}:{act['id']}"
    mood = state["a_mood"] if rng.random() < 0.7 else _wc(rng, dims["a_mood"])
    tone = _wc(rng, dims["a_tone"])
    convo = "\n".join(("A：" if r == "A" else "B：") + m for r, m in hist[-10:])
    prompt = (
        "下面是两个对象的微信聊天记录，请你替有真实生活的普通人 A 发下一条消息。\n"
        "A 不是在问AI助手，而是随手聊天：可以自由编自己的日常、吃饭、上班、情绪吐槽、玩笑或扔难题。"
        "先接住 B 上一句的内容；想换话头时用半句自然过渡，禁止生硬跳题，也别反复绕同一个梗。\n"
        f"- 这句方向：{act['instruction']}\n"
        f"- 长度节奏：{tier_desc}\n"
        f"- 心情：{mood['zh']}\n"
        f"- 口吻：{tone['zh']}\n"
        "不用 markdown，别刻意用 emoji，不要复读上一句。只输出 A 发出的消息，不要加引号或“A：”。\n\n"
        f"{convo}\nA："
    )
    temp = min(1.08, 0.92 + 0.06 * state["quality_att"])
    return ([{"role": "user", "content": prompt}], max_tok, temp,
            {"tag": f"{act_tag}|{tier}", "is_pivot": bool(loop_word)})


def load_done_ids(out_path):
    done = set()
    if not os.path.exists(out_path):
        return done
    with open(out_path, encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
                if rec.get("type") == "dialogue" and rec.get("seed_id") is not None:
                    done.add(rec["seed_id"])
            except Exception:
                continue
    return done


def load_model_counts(out_path):
    """Count previously committed requests per endpoint ID (provider:model:kN) from existing JSONL."""
    counts = collections.Counter()
    if not os.path.exists(out_path):
        return {}
    with open(out_path, encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
                if rec.get("type") != "dialogue":
                    continue
                used = rec.get("endpoints_used") or []
                for eid in used:
                    if isinstance(eid, str) and eid:
                        counts[eid] += 1
            except Exception:
                continue
    return dict(counts)


class AsyncDistillPipeline:
    def __init__(
        self,
        scheduler: MultiTokenScheduler,
        out_path,
        max_active_dialogues=32,
        max_workers=24,
        rounds=9,
        max_quality_retries=2,
        max_api_retries=4,
        allow_failover=True,
        min_usable_rounds=5,
        seed=20261225,
        telemetry_interval_s=10.0,
        stop_event=None,
    ):
        self.scheduler = scheduler
        self.out_path = out_path
        self.max_active = max(1, int(max_active_dialogues))
        self.max_workers = max(1, int(max_workers))
        self.rounds = max(1, int(rounds))
        self.max_quality_retries = max(0, int(max_quality_retries))
        self.max_api_retries = max(0, int(max_api_retries))
        self.allow_failover = bool(allow_failover)
        self.min_usable_rounds = max(1, int(min_usable_rounds))
        self.base_seed = int(seed)
        self.telemetry_interval_s = float(telemetry_interval_s)
        self.stop_event = stop_event or threading.Event()

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._heap = []  # (ready_ts, priority, seq, state)
        self._seq = 0
        self._active = 0
        self._in_flight_jobs = 0
        self._done_count = 0
        self._status_counts = collections.Counter()
        self._pending_seeds = collections.deque()
        self._fout = None

    def _new_state(self, idx, seed_row):
        rng = random.Random(self.base_seed + idx * 7919)
        bucket = seed_row.get("bucket") or "banter_chat"
        if bucket not in B_POOL["buckets"]:
            bucket = "banter_chat"
        text = (seed_row.get("text") or seed_row.get("rewritten_text") or "").strip()
        return {
            "idx": idx,
            "seed_id": seed_row["id"],
            "seed": seed_row,
            "bucket": bucket,
            "anchor": text[:40],
            "b_mood": _wc(rng, B_POOL["dimensions"]["mood"]),
            "a_mood": _wc(rng, A_POOL["dimensions"]["a_mood"]),
            "preferred_b_model": seed_row.get("preferred_b_model"),
            "preferred_a_model": seed_row.get("preferred_a_model"),
            "preferred_b_provider": seed_row.get("preferred_b_provider"),
            "preferred_a_provider": seed_row.get("preferred_a_provider"),
            "hist": [("A", text)],
            "turns": [],
            "cur_round": 1,
            "next_speaker": "B",
            "last_pivot_r": -99,
            "quality_att": 0,
            "api_att": 0,
            "exclude_eps": set(),
            "rng": rng,
            "last_err": None,
            "status": "in_progress",
            "endpoints_used": [],
        }

    def _push_task(self, state, ready_ts=0.0, priority=0):
        with self._cond:
            self._seq += 1
            heapq.heappush(self._heap, (ready_ts, priority, self._seq, state))
            self._cond.notify_all()

    def _write_dialogue(self, state):
        rec = {
            "type": "dialogue",
            "seed_id": state["seed_id"],
            "bucket": state["bucket"],
            "status": state["status"],
            "rounds_done": len(state["turns"]),
            "last_err": state["last_err"],
            "turns": state["turns"],
            "endpoints_used": state["endpoints_used"],
        }
        with self._cond:
            self._fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self._fout.flush()
            os.fsync(self._fout.fileno())
            self._active -= 1
            self._done_count += 1
            self._status_counts[state["status"]] += 1
            self._cond.notify_all()

    def _finish_state(self, state, status, err=None):
        state["status"] = status
        if err is not None:
            state["last_err"] = str(err)[:200]
        self._write_dialogue(state)

    def _run_job(self, ep, state):
        speaker = state["next_speaker"]
        msgs, max_tok, temp, meta = build_turn_prompt(state, speaker, state["rng"])
        recorded = False
        try:
            res = ep.invoke(msgs, max_tokens=max_tok, temperature=temp)
            self.scheduler.record_outcome(ep, committed=True)
            recorded = True
        except EndpointError as e:
            if not recorded:
                self.scheduler.record_outcome(ep, committed=False)
                recorded = True
            state["exclude_eps"].add(ep.endpoint_id)
            state["api_att"] += 1
            state["last_err"] = str(e)[:160]
            if not e.retryable or state["api_att"] > self.max_api_retries:
                if len(state["turns"]) >= self.min_usable_rounds:
                    self._finish_state(state, "partial_api_fail", e)
                else:
                    self._finish_state(state, "dropped_api_fail", e)
            else:
                # Requeue immediately (0 delay!) so scheduler routes to a different healthy endpoint.
                # Check against ROLE-ELIGIBLE endpoints only (fixes livelock when a provider only supports one role).
                role_eps = [e.endpoint_id for e in self.scheduler.endpoints if e.supports_role(speaker)]
                if role_eps and all(eid in state["exclude_eps"] for eid in role_eps):
                    state["exclude_eps"].clear()
                    delay = min(5.0, 0.4 * (2 ** min(4, state["api_att"] - 1)))
                else:
                    delay = 0.0
                self._push_task(state, ready_ts=time.monotonic() + delay, priority=0)
            return
        except Exception:
            if not recorded:
                self.scheduler.record_outcome(ep, committed=False)
                recorded = True
            raise

        # Successful API response -> check output quality guards
        state["exclude_eps"].clear()
        state["api_att"] = 0
        txt = clean_script_reply(res["text"])
        if speaker == "A" and txt and "\n" in txt:
            parts = [p.strip() for p in txt.splitlines() if p.strip()]
            if len(parts) >= 2 and is_echo_windowed(parts[0], state["hist"], "A", thresh=0.45):
                txt = "\n".join(parts[1:])

        bad = (
            not txt
            or is_echo_windowed(txt, state["hist"], speaker)
            or has_zh_glitch(txt)
            or (speaker == "B" and (has_assistant_smell(txt) or has_fake_life_hallucination(txt)))
        )
        if bad:
            state["quality_att"] += 1
            if state["quality_att"] <= self.max_quality_retries:
                self._push_task(state, ready_ts=0.0, priority=0)
                return
            # Exhausted quality retries -> salvage if enough rounds, else drop
            if len(state["turns"]) >= self.min_usable_rounds:
                self._finish_state(state, "complete_truncated_quality", "quality_retry_exhausted")
            else:
                self._finish_state(state, "dropped_quality", "quality_retry_exhausted")
            return

        # Accept turn and advance dialogue state machine
        state["quality_att"] = 0
        state["endpoints_used"].append(res["endpoint_id"])
        if meta["is_pivot"]:
            state["last_pivot_r"] = state["cur_round"]
        state["hist"].append((speaker, txt))

        if speaker == "B":
            state["turns"].append({
                "round": state["cur_round"],
                "user": state["hist"][-2][1],
                "assistant": txt,
                "b_tag": meta["tag"],
                "b_endpoint": res["endpoint_id"],
                "b_model": res["model"],
                "b_lat_s": res["latency_s"],
            })
            if state["cur_round"] >= self.rounds:
                self._finish_state(state, "complete")
                return
            state["cur_round"] += 1
            state["next_speaker"] = "A"
            self._push_task(state, ready_ts=0.0, priority=0)
        else:
            state["turns"][-1]["a_next_tag"] = meta["tag"]
            state["turns"][-1]["a_next_endpoint"] = res["endpoint_id"]
            state["next_speaker"] = "B"
            self._push_task(state, ready_ts=0.0, priority=0)

    def _submit_wrapper(self, ep, state):
        try:
            self._run_job(ep, state)
        finally:
            with self._cond:
                self._in_flight_jobs -= 1
                self._cond.notify_all()

    def run(self, seeds, resume=True, log_fn=lambda msg: print(msg, flush=True)):
        os.makedirs(os.path.dirname(self.out_path) or ".", exist_ok=True)
        done_ids = load_done_ids(self.out_path) if resume else set()
        if resume and self.scheduler.comp_enabled:
            prev_counts = load_model_counts(self.out_path)
            if prev_counts:
                self.scheduler.seed_counts(prev_counts)
                log_fn(f"[pipeline] resume seeded composition counts: {prev_counts}")
        todo = [s for s in seeds if s["id"] not in done_ids]
        self._pending_seeds = collections.deque(enumerate(todo))
        self._fout = open(self.out_path, "a", encoding="utf-8")
        t0 = time.monotonic()
        last_tel = t0
        total_todo = len(todo)

        log_fn(
            f"[pipeline] total={len(seeds)} skipped_resume={len(seeds) - total_todo} "
            f"todo={total_todo} max_active={self.max_active} workers={self.max_workers} "
            f"endpoints={len(self.scheduler.endpoints)}"
        )

        try:
            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                while not self.stop_event.is_set():
                    with self._cond:
                        # Top up active dialogues to keep pipeline saturated (zero wave bubbles)
                        while self._active < self.max_active and self._pending_seeds:
                            idx, seed_row = self._pending_seeds.popleft()
                            self._active += 1
                            st = self._new_state(idx, seed_row)
                            self._seq += 1
                            heapq.heappush(self._heap, (0.0, 1, self._seq, st))

                        if not self._pending_seeds and not self._heap and self._in_flight_jobs == 0:
                            break

                        now = time.monotonic()
                        if self.telemetry_interval_s > 0 and (now - last_tel) >= self.telemetry_interval_s:
                            last_tel = now
                            log_fn(
                                f"[telemetry] done={self._done_count}/{total_todo} "
                                f"active={self._active} q={len(self._heap)} inflight={self._in_flight_jobs} "
                                f"status={dict(self._status_counts)} | {self.scheduler.format_telemetry()}"
                            )

                        # Try to dispatch ready tasks without blocking on any single provider
                        deferred = []
                        dispatched = 0
                        while self._heap and self._in_flight_jobs < self.max_workers:
                            ready_ts, prio, seq, st = heapq.heappop(self._heap)
                            if ready_ts > now:
                                deferred.append((ready_ts, prio, seq, st))
                                continue
                            spk = st["next_speaker"]
                            pref_m = st["preferred_b_model"] if spk == "B" else st["preferred_a_model"]
                            pref_p = st["preferred_b_provider"] if spk == "B" else st["preferred_a_provider"]
                            ep = self.scheduler.try_acquire(
                                role=spk,
                                preferred_model=pref_m,
                                preferred_provider=pref_p,
                                allow_failover=self.allow_failover,
                                exclude=st["exclude_eps"],
                            )
                            if ep is None:
                                wait_s = self.scheduler.next_wait_s(
                                    role=spk,
                                    preferred_model=pref_m,
                                    preferred_provider=pref_p,
                                    allow_failover=self.allow_failover,
                                    exclude=st["exclude_eps"],
                                )
                                deferred.append((now + min(wait_s, 0.5), prio, seq, st))
                                continue
                            self._in_flight_jobs += 1
                            pool.submit(self._submit_wrapper, ep, st)
                            dispatched += 1

                        for item in deferred:
                            heapq.heappush(self._heap, item)

                        if dispatched == 0:
                            sleep_s = 0.05
                            if self._heap:
                                next_ts = min(x[0] for x in self._heap)
                                sleep_s = max(0.01, min(0.2, next_ts - time.monotonic()))
                            self._cond.wait(timeout=sleep_s)
        finally:
            self._fout.flush()
            os.fsync(self._fout.fileno())
            self._fout.close()

        wall = round(time.monotonic() - t0, 2)
        summary = {
            "total": len(seeds),
            "skipped_resume": len(seeds) - total_todo,
            "processed": self._done_count,
            "status_counts": dict(self._status_counts),
            "wall_s": wall,
            "endpoints": self.scheduler.telemetry(),
            "composition": self.scheduler.composition_summary(),
        }
        log_fn(f"[pipeline] DONE in {wall}s | {dict(self._status_counts)} | {self.scheduler.format_telemetry()}")
        return summary
