"""OpenAI-compatible provider with JSONL caching, thread-safe concurrency pacing,
global 429 cooldown, and exponential backoff with jitter.
Reads API key from env (SF_API_KEY / SN_API_KEY / OPENAI_API_KEY); never writes keys to disk.
"""
import hashlib
import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request

DEFAULT_URL = "https://api.siliconflow.cn/v1/chat/completions"
RETRYABLE_HTTP = (429, 500, 502, 503, 504)


def strip_think(text):
    text = text or ""
    if "</think>" in text:
        _, rec = text.rsplit("</think>", 1)
        return rec.strip(), True
    if "<think>" in text:
        return "", True
    return text.strip(), False


def _cache_key(model, messages, max_tokens, temperature, extra):
    blob = json.dumps(
        {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "extra": extra,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]


def _parse_retry_after(headers):
    if not headers:
        return None
    raw = headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0.0, float(str(raw).strip()))
    except Exception:
        return None


class OpenAICompatProvider:
    def __init__(
        self,
        model,
        base_url=DEFAULT_URL,
        api_key=None,
        cache_path=None,
        timeout=30,
        retries=5,
        enable_thinking=False,
        thinking_mode="enable_thinking",
        backoff_base=1.5,
        backoff_cap=30.0,
        max_concurrency=None,
        min_interval_s=0.0,
    ):
        self.model = model
        self.base_url = base_url
        self.api_key = (
            api_key
            or os.environ.get("SF_API_KEY")
            or os.environ.get("SN_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
        )
        if not self.api_key:
            raise RuntimeError("Missing API key: set SF_API_KEY, SN_API_KEY, or OPENAI_API_KEY")
        self.timeout = timeout
        self.retries = retries
        self.enable_thinking = enable_thinking
        self.thinking_mode = thinking_mode
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self.min_interval_s = max(0.0, float(min_interval_s))
        self._sem = threading.Semaphore(max_concurrency) if max_concurrency else None
        self._pace_lock = threading.Lock()
        self._next_ok_ts = 0.0
        self._cache_lock = threading.Lock()
        self.cache_path = cache_path
        self.cache = {}
        self.stats = {"requests": 0, "ok": 0, "retries": 0, "http_429": 0, "failures": 0}
        if cache_path and os.path.exists(cache_path):
            with open(cache_path, encoding="utf-8") as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                        self.cache[rec["key"]] = rec
                    except Exception:
                        continue

    def _thinking_payload(self):
        if self.thinking_mode == "enable_thinking":
            return {"enable_thinking": self.enable_thinking}
        if self.thinking_mode == "reasoning_effort":
            return {"reasoning_effort": "none" if not self.enable_thinking else "low"}
        if self.thinking_mode == "thinking_disabled":
            return {} if self.enable_thinking else {"thinking": {"type": "disabled"}}
        return {}

    def _wait_turn(self):
        """Thread-safe pacing + global 429 cooldown so parallel threads don't dogpile."""
        while True:
            with self._pace_lock:
                now = time.monotonic()
                wait = self._next_ok_ts - now
                if wait <= 0:
                    if self.min_interval_s > 0:
                        self._next_ok_ts = now + self.min_interval_s
                    return
            time.sleep(min(wait, 5.0))

    def _push_cooldown(self, delay_s):
        """Broadcast a shared cooldown window after a 429 or transient overload."""
        with self._pace_lock:
            target = time.monotonic() + max(0.0, delay_s)
            if target > self._next_ok_ts:
                self._next_ok_ts = target

    def _backoff_delay(self, attempt, retry_after=None):
        if retry_after is not None:
            return min(self.backoff_cap, retry_after + random.uniform(0.1, 0.6))
        exp = min(self.backoff_cap, self.backoff_base * (2 ** attempt))
        # Equal jitter: keeps delay bounded while spreading concurrent retries out
        return exp * 0.5 + random.uniform(0.0, exp * 0.5)

    def _save_cache(self, rec):
        if not self.cache_path:
            return
        with self._cache_lock:
            os.makedirs(os.path.dirname(self.cache_path) or ".", exist_ok=True)
            with open(self.cache_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self.cache[rec["key"]] = rec

    def _do_request(self, body):
        if self._sem is not None:
            self._sem.acquire()
        try:
            self._wait_turn()
            req = urllib.request.Request(
                self.base_url,
                data=body,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        finally:
            if self._sem is not None:
                self._sem.release()

    def chat(self, messages, max_tokens=120, temperature=0.8, top_p=0.95, use_cache=True):
        think_kv = self._thinking_payload()
        extra = {"top_p": top_p, **think_kv}
        key = _cache_key(self.model, messages, max_tokens, temperature, extra)
        if use_cache:
            with self._cache_lock:
                if key in self.cache:
                    hit = dict(self.cache[key])
                    hit["cached"] = True
                    return hit

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            **think_kv,
        }
        body = json.dumps(payload).encode("utf-8")
        last_err = None
        for attempt in range(self.retries + 1):
            t0 = time.time()
            with self._pace_lock:
                self.stats["requests"] += 1
            try:
                data = self._do_request(body)
                dt = round(time.time() - t0, 2)
                choice = data["choices"][0]
                raw = choice["message"].get("content") or ""
                text, had_think = strip_think(raw)
                rec = {
                    "key": key,
                    "model": self.model,
                    "text": text,
                    "raw": raw,
                    "had_think": had_think,
                    "finish_reason": choice.get("finish_reason"),
                    "usage": data.get("usage", {}),
                    "latency_s": dt,
                    "retries_used": attempt,
                    "error": None,
                }
                with self._pace_lock:
                    self.stats["ok"] += 1
                self._save_cache(rec)
                rec["cached"] = False
                return rec
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", errors="replace")[:400]
                last_err = f"HTTP {e.code}: {detail}"
                if e.code == 429:
                    with self._pace_lock:
                        self.stats["http_429"] += 1
                if e.code in RETRYABLE_HTTP and attempt < self.retries:
                    delay = self._backoff_delay(attempt, _parse_retry_after(e.headers))
                    if e.code == 429:
                        self._push_cooldown(delay)
                    with self._pace_lock:
                        self.stats["retries"] += 1
                    time.sleep(delay)
                    continue
                break
            except Exception as e:
                last_err = str(e)
                if attempt < self.retries:
                    delay = self._backoff_delay(attempt)
                    with self._pace_lock:
                        self.stats["retries"] += 1
                    time.sleep(delay)
                    continue
                break
        with self._pace_lock:
            self.stats["failures"] += 1
        return {
            "key": key,
            "model": self.model,
            "text": "",
            "raw": "",
            "had_think": False,
            "finish_reason": "error",
            "usage": {},
            "latency_s": 0.0,
            "retries_used": self.retries,
            "error": last_err,
            "cached": False,
        }


def clean_script_reply(text):
    """Strip common script-continuation artifacts (speaker label, stray leading colon, repeated B: turns, outer quotes)."""
    t = (text or "").strip()
    t = re.sub(r"^(?:B|乙|朋友B|回复|答)\s*[:：]\s*", "", t).strip()
    t = re.sub(r"^[:：]\s*", "", t).strip()
    # Stop if the model starts emitting another speaker line (A: or B:)
    t = re.split(r"\n\s*(?:A|B|甲|乙|朋友A|朋友B|对方|用户|我)\s*[:：]", t, maxsplit=1)[0].strip()
    if len(t) >= 2 and ((t[0] == "“" and t[-1] == "”") or (t[0] == '"' and t[-1] == '"')):
        t = t[1:-1].strip()
    return t
