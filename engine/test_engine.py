"""Automated fault-injection test suite for chat-lab/engine (zero API cost).
Tests:
  1. AIMD adaptive concurrency decrease on 429 and increase on successes.
  2. Circuit breaker open -> instant failover to healthy backup -> half-open recovery.
  3. Slow-provider isolation (fast provider takes bulk of traffic, no wave bubbles).
  4. End-to-end async pipeline + incremental JSONL checkpointing + resume.
  5. v4 guards: windowed echo, topic-loop detection, stray EN glitch filter.
"""
import json
import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from engine.endpoint import EndpointError, EndpointState
from engine.pipeline import (
    AsyncDistillPipeline,
    detect_topic_loop,
    has_zh_glitch,
    is_echo_windowed,
)
from engine.scheduler import MultiTokenScheduler


def _ok_resp(text):
    return {
        "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 80, "completion_tokens": 20},
    }


def _unique_mock_tx(delay=0.0):
    ctr = {"n": 0}
    lk = threading.Lock()
    pool = [
        "这事儿我前两天也碰上过，真是挺折腾人的，不过习惯了也就那样。",
        "对了刚想起晚饭还没着落，你打算点外卖还是自己随便煮点？",
        "哈哈哈没那么夸张，我平时也就是随口吐槽两句，转头就忘了。",
        "昨天路过楼下水果店买了几斤橙子，酸甜挺解腻的。",
        "周末本来想早起出门逛逛，结果一觉睡到中午直接躺平。",
        "那种复杂活儿我可接不住，还是交给专业工具弄更省心。",
    ]

    def tx(ep, payload, timeout):
        if delay:
            time.sleep(delay)
        with lk:
            i = ctr["n"]
            ctr["n"] += 1
        nouns = "橙子 苹果 葡萄 香蕉 咖啡 奶茶 泡面 饺子 烧烤 火锅 绿萝 多肉 电影 音乐 书本 耳机 键盘 鼠标 操场 地铁 公交 晚霞 暴雨 微风".split()
        verbs = "路过 遇到 想起 试了 买了 看了 听了 聊到 碰上 顺手 刚去 准备".split()
        a = nouns[i % len(nouns)]
        b = nouns[(i * 7 + 3) % len(nouns)]
        c = verbs[(i * 5 + 1) % len(verbs)]
        tails = [
            f"真是稀奇，头一回听说{a}跟{b}凑一块。",
            f"听完感觉{b}比{a}更有盼头点。",
            f"替你纠结下{a}，换谁也犯嘀咕。",
            f"咋突然冒出{b}这个念头来？",
            f"这下{a}算把{b}给衬出来了。",
        ]
        return _ok_resp(f"({i}){c}{a}？{tails[i % len(tails)]}")

    return tx


def test_aimd_and_circuit_breaker():
    state = {"fail": True}

    def flaky(ep, payload, timeout):
        if state["fail"]:
            raise EndpointError("HTTP 429: rate limit", status_code=429, retryable=True, retry_after=0.02)
        return _ok_resp("恢复成功")

    ep = EndpointState(
        "p:m:k0", "p", "m", "http://mock", "k",
        max_concurrency=4, init_concurrency=4,
        backoff_base=0.02, backoff_cap=0.1,
        cb_fail_threshold=3, cb_open_s=0.15, aimd_success_step=2,
        transport=flaky,
    )
    for _ in range(3):
        w = ep.next_available_in()
        if w > 0:
            time.sleep(w + 0.01)
        assert ep.try_acquire()
        try:
            ep.invoke([{"role": "user", "content": "hi"}])
        except EndpointError:
            pass
    snap = ep.snapshot()
    assert snap["cb"] == "open", snap
    assert snap["cur_limit"] == 1, snap
    assert not ep.try_acquire(), "open circuit must reject"

    # Wait for half-open recovery
    state["fail"] = False
    time.sleep(0.18)
    assert ep.try_acquire(), "half-open probe should be allowed"
    ep.invoke([{"role": "user", "content": "hi"}])
    assert ep.snapshot()["cb"] == "closed"
    for _ in range(2):
        assert ep.try_acquire()
        ep.invoke([{"role": "user", "content": "hi"}])
    assert ep.snapshot()["cur_limit"] == 2, ep.snapshot()
    print("[PASS] test_aimd_and_circuit_breaker")


def test_failover_and_slow_isolation():
    def dead_tx(ep, payload, timeout):
        raise EndpointError("HTTP 429: always limited", status_code=429, retryable=True, retry_after=0.5)

    slow_ep = EndpointState(
        "slow:m:k0", "slow", "m", "http://mock", "k",
        roles=("A", "B"), max_concurrency=4, cb_fail_threshold=2, cb_open_s=10.0,
        transport=dead_tx,
    )
    fast_ep = EndpointState(
        "fast:m:k0", "fast", "m", "http://mock", "k",
        roles=("A", "B"), max_concurrency=6,
        transport=_unique_mock_tx(delay=0.005),
    )
    sched = MultiTokenScheduler([slow_ep, fast_ep])
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out.jsonl")
        seeds = [{"id": f"s{i}", "bucket": "banter_chat", "text": f"测试话题{i}，聊聊平时怎么放松"} for i in range(12)]
        pipe = AsyncDistillPipeline(
            sched, out, max_active_dialogues=6, max_workers=8, rounds=5,
            max_api_retries=4, telemetry_interval_s=0,
        )
        t0 = time.monotonic()
        summary = pipe.run(seeds, resume=False, log_fn=lambda _: None)
        wall = time.monotonic() - t0
        assert summary["status_counts"].get("complete") == 12, summary
        assert slow_ep.snapshot()["http_429"] >= 1, slow_ep.snapshot()
        assert slow_ep.snapshot()["cur_limit"] <= 2, slow_ep.snapshot()
        assert fast_ep.snapshot()["ok"] > slow_ep.snapshot()["requests"] * 10
        assert wall < 5.0, f"pipeline should not stall on failing provider (wall={wall:.2f}s)"
    print(f"[PASS] test_failover_and_slow_isolation (wall={wall:.2f}s, slow_429={slow_ep.snapshot()['http_429']}, fast_ok={fast_ep.snapshot()['ok']})")


def test_slow_provider_no_bubble():
    """Fast provider should serve far more requests than a 200ms slow provider."""
    fast_ep = EndpointState("fast:m:k0", "fast", "m", "http://mock", "k",
                            roles=("A", "B"), max_concurrency=4,
                            transport=_unique_mock_tx(delay=0.005))
    slow_ep = EndpointState("slow:m:k0", "slow", "m", "http://mock", "k",
                            roles=("A", "B"), max_concurrency=2,
                            transport=_unique_mock_tx(delay=0.12))
    sched = MultiTokenScheduler([fast_ep, slow_ep])
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out.jsonl")
        seeds = [{"id": f"b{i}", "bucket": "vent_emotion", "text": f"今天有点累，聊聊第{i}件小事"} for i in range(10)]
        pipe = AsyncDistillPipeline(
            sched, out, max_active_dialogues=6, max_workers=6, rounds=4, telemetry_interval_s=0,
        )
        summary = pipe.run(seeds, resume=False, log_fn=lambda _: None)
        assert summary["status_counts"].get("complete") == 10, summary
        f_ok = fast_ep.snapshot()["ok"]
        s_ok = slow_ep.snapshot()["ok"]
        assert f_ok > s_ok * 2, f"expected fast >> slow, got fast={f_ok} slow={s_ok}"
    print(f"[PASS] test_slow_provider_no_bubble (fast_ok={f_ok}, slow_ok={s_ok})")


def test_resume_checkpoint():
    sched = MultiTokenScheduler([
        EndpointState("fast:m:k0", "fast", "m", "http://mock", "k",
                      roles=("A", "B"), max_concurrency=4, transport=_unique_mock_tx())
    ])
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "resume.jsonl")
        seeds = [{"id": f"r{i}", "bucket": "chat_01", "text": f"话题{i}"} for i in range(6)]
        # Pre-seed 2 completed dialogues
        with open(out, "w", encoding="utf-8") as f:
            for sid in ("r0", "r1"):
                f.write(json.dumps({"type": "dialogue", "seed_id": sid, "status": "complete", "turns": []}) + "\n")
        pipe = AsyncDistillPipeline(sched, out, max_active_dialogues=4, max_workers=4, rounds=3, telemetry_interval_s=0)
        summary = pipe.run(seeds, resume=True, log_fn=lambda _: None)
        assert summary["skipped_resume"] == 2 and summary["processed"] == 4, summary
        lines = [json.loads(l) for l in open(out, encoding="utf-8")]
        assert len(lines) == 6
    print("[PASS] test_resume_checkpoint")


def test_v4_guards():
    from engine.pipeline import has_fake_life_hallucination
    from provider import clean_script_reply

    assert has_zh_glitch("听你说away，今天这天气真够热的") is True
    assert has_zh_glitch("这个用Python写起来挺麻烦的") is False
    assert clean_script_reply("：这情况真常见啊") == "这情况真常见啊"
    assert has_fake_life_hallucination("我刚吃了碗牛肉面，可香了") is not None
    assert has_fake_life_hallucination("我老板今天也让我改了五遍") is not None
    assert has_fake_life_hallucination("听着就很香，只能隔着屏幕替你馋一下") is None
    assert has_fake_life_hallucination("这题我算不准，你回头算出来跟我说一声呗") is None
    hist = [("A", "今天又去楼下吃火锅了"), ("B", "我也想吃火锅了")]
    assert is_echo_windowed("我也想吃火锅了", hist, "B") is True
    assert is_echo_windowed("晚点要不要去逛街看电影", hist, "B") is False
    loop_hist = [
        ("A", "这猫转圈转到怀疑人生"),
        ("B", "猫转圈确实挺搞笑"),
        ("A", "这猫是不是永动机转圈"),
        ("B", "猫转圈玩得真开心"),
        ("A", "继续转圈不停"),
        ("B", "算了别提转圈了"),
    ]
    assert detect_topic_loop(loop_hist, window=8, min_hits=4) == "转圈"
    print("[PASS] test_v4_guards")


if __name__ == "__main__":
    test_aimd_and_circuit_breaker()
    test_failover_and_slow_isolation()
    test_slow_provider_no_bubble()
    test_resume_checkpoint()
    test_v4_guards()
    print("\nALL ENGINE TESTS PASSED!")
