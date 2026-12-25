"""Per-endpoint runtime state: AIMD adaptive concurrency, token pacing,
global 429 cooldown, circuit breaker, and HTTP transport.
Never stores or logs raw API keys.
"""
import json
import random
import threading
import time
import urllib.error
import urllib.request

from provider import strip_think

RETRYABLE_HTTP = (429, 500, 502, 503, 504)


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


class EndpointError(Exception):
    def __init__(self, message, status_code=None, retryable=True, retry_after=None):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.retry_after = retry_after


class EndpointState:
    def __init__(
        self,
        endpoint_id,
        provider_name,
        model,
        base_url,
        api_key,
        roles=("A", "B"),
        weight=1.0,
        thinking_mode="enable_thinking",
        enable_thinking=False,
        max_concurrency=8,
        init_concurrency=None,
        min_interval_s=0.0,
        timeout=30.0,
        backoff_base=1.5,
        backoff_cap=30.0,
        cb_fail_threshold=5,
        cb_open_s=20.0,
        aimd_success_step=6,
        max_share=None,
        transport=None,
    ):
        self.endpoint_id = endpoint_id
        self.provider_name = provider_name
        self.model = model
        self.base_url = base_url.rstrip("/")
        if not self.base_url.endswith("/chat/completions"):
            self.base_url = self.base_url + "/chat/completions"
        self.api_key = api_key
        self.roles = tuple(roles)
        self.weight = max(0.1, float(weight))
        self.thinking_mode = thinking_mode
        self.enable_thinking = enable_thinking
        self.max_concurrency = max(1, int(max_concurrency))
        self.cur_limit = max(1, min(self.max_concurrency, int(init_concurrency or max_concurrency)))
        self.min_interval_s = max(0.0, float(min_interval_s))
        self.timeout = float(timeout)
        self.backoff_base = float(backoff_base)
        self.backoff_cap = float(backoff_cap)
        self.cb_fail_threshold = max(1, int(cb_fail_threshold))
        self.cb_open_s = float(cb_open_s)
        self.aimd_success_step = max(1, int(aimd_success_step))
        if max_share is not None:
            ms = float(max_share)
            if not (0.0 < ms <= 1.0):
                raise ValueError(f"max_share must be in (0, 1], got {max_share!r} for {endpoint_id}")
            self.max_share = ms
        else:
            self.max_share = None
        # Optional callable(endpoint, payload, timeout) -> dict for mock/unit testing
        self._transport = transport

        self._lock = threading.Lock()
        self.in_flight = 0
        self._next_ok_ts = 0.0
        self._consec_ok = 0
        self._consec_fail = 0
        self._cb_state = "closed"  # closed | open | half_open
        self._cb_open_until = 0.0
        self._lat_ewma = 2.0  # seconds, smoothed
        self._tps_ewma = 0.0
        self.stats = {
            "requests": 0,
            "ok": 0,
            "http_429": 0,
            "http_5xx": 0,
            "timeouts": 0,
            "other_errors": 0,
            "comp_tokens": 0,
            "prompt_tokens": 0,
            "wall_s": 0.0,
        }

    def _thinking_payload(self):
        if self.thinking_mode == "enable_thinking":
            return {"enable_thinking": self.enable_thinking}
        if self.thinking_mode == "reasoning_effort":
            return {"reasoning_effort": "none" if not self.enable_thinking else "low"}
        if self.thinking_mode == "thinking_disabled":
            return {} if self.enable_thinking else {"thinking": {"type": "disabled"}}
        return {}

    def supports_role(self, role):
        return role is None or role in self.roles

    def try_acquire(self, now=None):
        """Non-blocking slot reservation. Returns True if reserved, False otherwise."""
        now = time.monotonic() if now is None else now
        with self._lock:
            if self._cb_state == "open":
                if now < self._cb_open_until:
                    return False
                self._cb_state = "half_open"
            # Only allow 1 probe request while half-open
            eff_limit = 1 if self._cb_state == "half_open" else self.cur_limit
            if self.in_flight >= eff_limit:
                return False
            if now < self._next_ok_ts:
                return False
            self.in_flight += 1
            if self.min_interval_s > 0:
                self._next_ok_ts = now + self.min_interval_s
            return True

    def next_available_in(self, now=None):
        """Seconds until this endpoint might accept another request (heuristic for sleep)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            if self._cb_state == "open":
                return max(0.01, self._cb_open_until - now)
            eff_limit = 1 if self._cb_state == "half_open" else self.cur_limit
            if self.in_flight >= eff_limit:
                return 0.05
            return max(0.0, self._next_ok_ts - now)

    def load_score(self):
        """Lower is better: weighted utilization + mild latency penalty."""
        with self._lock:
            util = self.in_flight / max(1, self.cur_limit)
            lat_pen = min(2.0, self._lat_ewma / 10.0)
            return (util + lat_pen) / self.weight

    def _record_success(self, dt, prompt_tok, comp_tok):
        with self._lock:
            self.in_flight = max(0, self.in_flight - 1)
            self.stats["requests"] += 1
            self.stats["ok"] += 1
            self.stats["prompt_tokens"] += prompt_tok
            self.stats["comp_tokens"] += comp_tok
            self.stats["wall_s"] += dt
            self._lat_ewma = 0.7 * self._lat_ewma + 0.3 * dt
            if dt > 0 and comp_tok > 0:
                cur_tps = comp_tok / dt
                self._tps_ewma = cur_tps if self._tps_ewma == 0.0 else (0.7 * self._tps_ewma + 0.3 * cur_tps)
            self._consec_fail = 0
            self._consec_ok += 1
            if self._cb_state == "half_open":
                self._cb_state = "closed"
                self.cur_limit = max(1, self.cur_limit)
            # AIMD additive increase after consecutive successes
            if self._consec_ok >= self.aimd_success_step:
                self._consec_ok = 0
                if self.cur_limit < self.max_concurrency:
                    self.cur_limit += 1

    def _record_failure(self, dt, err: EndpointError):
        now = time.monotonic()
        with self._lock:
            self.in_flight = max(0, self.in_flight - 1)
            self.stats["requests"] += 1
            self.stats["wall_s"] += dt
            self._consec_ok = 0
            self._consec_fail += 1

            is_429 = err.status_code == 429
            is_5xx = err.status_code is not None and 500 <= err.status_code < 600
            is_timeout = "timed out" in str(err).lower() or "timeout" in str(err).lower()
            if is_429:
                self.stats["http_429"] += 1
            elif is_5xx:
                self.stats["http_5xx"] += 1
            elif is_timeout:
                self.stats["timeouts"] += 1
            else:
                self.stats["other_errors"] += 1

            # AIMD multiplicative decrease on 429 / timeout / 5xx
            if is_429 or is_timeout or is_5xx:
                self.cur_limit = max(1, self.cur_limit // 2)
                exp = min(self.backoff_cap, self.backoff_base * (2 ** min(6, self._consec_fail - 1)))
                delay = (
                    min(self.backoff_cap, err.retry_after + random.uniform(0.1, 0.5))
                    if err.retry_after is not None
                    else exp * 0.5 + random.uniform(0.0, exp * 0.5)
                )
                target = now + delay
                if target > self._next_ok_ts:
                    self._next_ok_ts = target

            # Circuit breaker trips on half-open failure or sustained errors
            if self._cb_state == "half_open" or self._consec_fail >= self.cb_fail_threshold:
                self._cb_state = "open"
                self._cb_open_until = now + self.cb_open_s
                self._consec_fail = 0

    def invoke(self, messages, max_tokens=120, temperature=0.9, top_p=0.95):
        """Execute ONE request assuming try_acquire() already succeeded.
        Always releases the reserved slot on exit.
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            **self._thinking_payload(),
        }
        t0 = time.monotonic()
        try:
            if self._transport is not None:
                data = self._transport(self, payload, self.timeout)
            else:
                body = json.dumps(payload).encode("utf-8")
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
                    data = json.loads(resp.read().decode("utf-8"))
            dt = time.monotonic() - t0
            choice = data["choices"][0]
            raw = choice["message"].get("content") or ""
            text, had_think = strip_think(raw)
            usage = data.get("usage") or {}
            pt = int(usage.get("prompt_tokens") or 0)
            ct = int(usage.get("completion_tokens") or 0)
            self._record_success(dt, pt, ct)
            return {
                "text": text,
                "raw": raw,
                "had_think": had_think,
                "finish_reason": choice.get("finish_reason"),
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "latency_s": round(dt, 3),
                "endpoint_id": self.endpoint_id,
                "provider": self.provider_name,
                "model": self.model,
            }
        except EndpointError as e:
            self._record_failure(time.monotonic() - t0, e)
            raise
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            err = EndpointError(
                f"HTTP {e.code}: {detail}",
                status_code=e.code,
                retryable=e.code in RETRYABLE_HTTP,
                retry_after=_parse_retry_after(e.headers),
            )
            self._record_failure(time.monotonic() - t0, err)
            raise err
        except Exception as e:
            err = EndpointError(str(e)[:200], status_code=None, retryable=True)
            self._record_failure(time.monotonic() - t0, err)
            raise err

    def snapshot(self):
        with self._lock:
            return {
                "id": self.endpoint_id,
                "provider": self.provider_name,
                "model": self.model,
                "in_flight": self.in_flight,
                "cur_limit": self.cur_limit,
                "max_limit": self.max_concurrency,
                "cb": self._cb_state,
                "lat_ewma_s": round(self._lat_ewma, 2),
                "tps_ewma": round(self._tps_ewma, 1),
                **self.stats,
            }
