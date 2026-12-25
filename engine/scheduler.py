"""Multi-token / multi-provider load-balancing scheduler with non-blocking failover.
Never reads or logs secret values beyond reading env vars to build EndpointState objects.
"""
import collections
import os
import threading
import time

from engine.endpoint import EndpointState


def _resolve_keys(spec):
    """Resolve one or more API keys from env var names only."""
    keys = []
    if spec.get("api_keys_env"):
        raw = os.environ.get(spec["api_keys_env"], "")
        keys = [k.strip() for k in raw.split(",") if k.strip()]
    if not keys and spec.get("api_key_env"):
        val = os.environ.get(spec["api_key_env"], "").strip()
        if val:
            keys = [val]
    return keys


def _model_key(ep):
    return f"{ep.provider_name}:{ep.model}"


class MultiTokenScheduler:
    def __init__(self, endpoints, composition=None):
        if not endpoints:
            raise ValueError("MultiTokenScheduler requires at least one endpoint")
        self.endpoints = list(endpoints)
        self._lock = threading.Lock()
        self._rr = 0

        # Composition cap config (disabled by default unless explicitly passed with enabled=True)
        comp = composition or {}
        self.comp_enabled = bool(comp.get("enabled", False))
        self.comp_default_max_share = float(comp.get("default_max_share", 0.60))
        if not (0.0 < self.comp_default_max_share <= 1.0):
            raise ValueError(
                f"composition.default_max_share must be in (0, 1], got {self.comp_default_max_share!r}"
            )
        self.comp_warmup = max(0, int(comp.get("warmup_requests", 20)))
        self.comp_slack = max(0.0, float(comp.get("slack", 2)))
        self.comp_pressure_alpha = max(0.0, float(comp.get("pressure_alpha", 1.5)))
        self.comp_window_size = max(0, int(comp.get("window_size", 100)))
        self.comp_window_slack = max(0.0, float(comp.get("window_slack", 0.10)))

        # Resolve per-model caps aggregated across all keys for (provider, model)
        self.model_caps = {}
        self._comp_ok = {}
        self._comp_inflight = {}
        for ep in self.endpoints:
            mk = _model_key(ep)
            cap = ep.max_share if ep.max_share is not None else self.comp_default_max_share
            if mk in self.model_caps:
                # If keys of the same logical model differ, keep the strictest cap
                self.model_caps[mk] = min(self.model_caps[mk], cap)
            else:
                self.model_caps[mk] = cap
                self._comp_ok[mk] = 0
                self._comp_inflight[mk] = 0

        self._comp_window = (
            collections.deque(maxlen=self.comp_window_size)
            if (self.comp_enabled and self.comp_window_size > 0)
            else None
        )

        if self.comp_enabled:
            cap_sum = sum(self.model_caps.values())
            if cap_sum < 1.0 - 1e-9:
                raise ValueError(
                    f"Infeasible composition caps: sum(max_share)={cap_sum:.3f} < 1.0 "
                    f"across models {self.model_caps}"
                )

    @classmethod
    def from_config(cls, config_dict, allow_missing_keys=False, composition=None):
        """Build scheduler from JSON config. One endpoint slot is created per API key."""
        endpoints = []
        for spec in config_dict.get("endpoints", []):
            if not spec.get("enabled", True):
                continue
            keys = _resolve_keys(spec)
            if not keys:
                if allow_missing_keys:
                    continue
                env_name = spec.get("api_keys_env") or spec.get("api_key_env")
                raise RuntimeError(f"Missing API key env var {env_name!r} for provider {spec.get('provider')}")
            for ki, key in enumerate(keys):
                eid = f"{spec['provider']}:{spec['model']}:k{ki}"
                endpoints.append(
                    EndpointState(
                        endpoint_id=eid,
                        provider_name=spec["provider"],
                        model=spec["model"],
                        base_url=spec["base_url"],
                        api_key=key,
                        roles=spec.get("roles", ["A", "B"]),
                        weight=spec.get("weight", 1.0),
                        thinking_mode=spec.get("thinking_mode", "enable_thinking"),
                        enable_thinking=spec.get("enable_thinking", False),
                        max_concurrency=spec.get("max_concurrency", 8),
                        init_concurrency=spec.get("init_concurrency"),
                        min_interval_s=spec.get("min_interval_s", 0.0),
                        timeout=spec.get("timeout", 30.0),
                        backoff_base=spec.get("backoff_base", 1.5),
                        backoff_cap=spec.get("backoff_cap", 30.0),
                        cb_fail_threshold=spec.get("cb_fail_threshold", 5),
                        cb_open_s=spec.get("cb_open_s", 20.0),
                        aimd_success_step=spec.get("aimd_success_step", 6),
                        max_share=spec.get("max_share"),
                    )
                )
        if not endpoints:
            raise RuntimeError("No active endpoints configured (check API key env vars and enabled flags)")
        eff_comp = composition if composition is not None else config_dict.get("composition")
        return cls(endpoints, composition=eff_comp)

    @classmethod
    def from_files(cls, providers_cfg, models_cfg, allow_missing_keys=False, composition=None):
        """Build scheduler from separated providers.json + models.json configs."""
        merged = []
        for m in models_cfg.get("models", []):
            if not m.get("enabled", True):
                continue
            pname = m["provider"]
            if pname not in providers_cfg or pname.startswith("_"):
                raise KeyError(f"Unknown provider {pname!r} referenced by model {m.get('model')!r}")
            pdefaults = {k: v for k, v in providers_cfg[pname].items() if not k.startswith("_")}
            spec = {**pdefaults, **m, "provider": pname}
            merged.append(spec)
        return cls.from_config(
            {"endpoints": merged},
            allow_missing_keys=allow_missing_keys,
            composition=composition,
        )

    def seed_counts(self, counts_by_model):
        """Seed initial succeeded request counts (e.g., when resuming from an existing JSONL).
        Keys can be 'provider:model' strings or endpoint IDs 'provider:model:k0'.
        """
        with self._lock:
            for raw_k, cnt in (counts_by_model or {}).items():
                n = int(cnt)
                if n <= 0:
                    continue
                if raw_k in self._comp_ok:
                    self._comp_ok[raw_k] += n
                else:
                    # Handle endpoint ID format provider:model:kN
                    parts = raw_k.rsplit(":", 1)
                    if len(parts) == 2 and parts[0] in self._comp_ok:
                        self._comp_ok[parts[0]] += n

    def _is_capped_locked(self, mk):
        if not self.comp_enabled:
            return False
        cap = self.model_caps.get(mk, self.comp_default_max_share)
        committed = self._comp_ok.get(mk, 0) + self._comp_inflight.get(mk, 0)
        total_ok = sum(self._comp_ok.values())
        total_inflight = sum(self._comp_inflight.values())
        total_committed = total_ok + total_inflight

        # Cumulative hard cap with cold-start smoothing
        base_total = max(total_committed, self.comp_warmup)
        allowed = cap * base_total + self.comp_slack
        if committed >= allowed:
            return True

        # Rolling window hard cap to prevent post-outage catch-up bursts
        if self._comp_window is not None:
            min_win = max(10, self.comp_window_size // 2)
            if len(self._comp_window) >= min_win:
                win_cnt = sum(1 for x in self._comp_window if x == mk) + self._comp_inflight.get(mk, 0)
                win_total = len(self._comp_window) + total_inflight
                if win_total > 0 and (win_cnt / win_total) > (cap + self.comp_window_slack):
                    return True

        return False

    def _pressure_multiplier_locked(self, mk):
        if not self.comp_enabled or self.comp_pressure_alpha <= 0.0:
            return 1.0
        total = sum(self._comp_ok.values()) + sum(self._comp_inflight.values())
        if total < 1:
            return 1.0
        committed = self._comp_ok.get(mk, 0) + self._comp_inflight.get(mk, 0)
        cap = self.model_caps.get(mk, self.comp_default_max_share)
        share = committed / total
        ratio = share / max(cap, 1e-6)
        return 1.0 + self.comp_pressure_alpha * (ratio * ratio)

    def record_outcome(self, ep, committed=True):
        """Release the in-flight composition reservation for `ep`.
        If committed=True (HTTP 200 success), count it toward the model's share and rolling window.
        If committed=False (429/timeout/error), roll back the reservation without counting it.
        """
        mk = _model_key(ep)
        with self._lock:
            cur_in = self._comp_inflight.get(mk, 0)
            self._comp_inflight[mk] = max(0, cur_in - 1)
            if committed:
                self._comp_ok[mk] = self._comp_ok.get(mk, 0) + 1
                if self._comp_window is not None:
                    self._comp_window.append(mk)

    def _candidates(self, role=None, model=None, provider=None, exclude=()):
        out = []
        for ep in self.endpoints:
            if ep.endpoint_id in exclude:
                continue
            if not ep.supports_role(role):
                continue
            if model and ep.model != model:
                continue
            if provider and ep.provider_name != provider:
                continue
            out.append(ep)
        return out

    def try_acquire(self, role=None, preferred_model=None, preferred_provider=None,
                    allow_failover=True, exclude=()):
        """Non-blocking weighted least-in-flight selection with composition caps.
        Tries preferred (provider/model) first; if none immediately available and
        allow_failover=True, falls back immediately to any healthy uncapped endpoint for `role`.
        Returns EndpointState (with slot + composition reserved) or None.
        """
        tiers = []
        if preferred_provider or preferred_model:
            tiers.append(self._candidates(role=role, model=preferred_model,
                                          provider=preferred_provider, exclude=exclude))
        if allow_failover or not (preferred_provider or preferred_model):
            tiers.append(self._candidates(role=role, exclude=exclude))

        now = time.monotonic()
        for cands in tiers:
            if not cands:
                continue
            # Rotate tie-breaking deterministically so equal-score keys share load evenly.
            # Lock order: scheduler._lock -> ep._lock (never reverse).
            with self._lock:
                start = self._rr % len(cands)
                self._rr += 1
                rotated = cands[start:] + cands[:start]
                eligible = []
                for ep in rotated:
                    mk = _model_key(ep)
                    if self._is_capped_locked(mk):
                        continue
                    score = ep.load_score() * self._pressure_multiplier_locked(mk)
                    eligible.append((score, ep, mk))
                eligible.sort(key=lambda item: item[0])
                for _score, ep, mk in eligible:
                    if ep.try_acquire(now=now):
                        self._comp_inflight[mk] = self._comp_inflight.get(mk, 0) + 1
                        return ep
        return None

    def next_wait_s(self, role=None, preferred_model=None, preferred_provider=None,
                    allow_failover=True, exclude=()):
        cands = (
            self._candidates(role=role, exclude=exclude)
            if (allow_failover or not (preferred_provider or preferred_model))
            else self._candidates(role=role, model=preferred_model,
                                  provider=preferred_provider, exclude=exclude)
        )
        if not cands:
            return 0.1
        now = time.monotonic()
        waits = []
        with self._lock:
            for ep in cands:
                mk = _model_key(ep)
                if self._is_capped_locked(mk):
                    continue
                waits.append(ep.next_available_in(now=now))
        if not waits:
            # All candidates are currently capped; idle briefly until in-flight requests shift shares
            return 0.05
        return max(0.01, min(waits))

    def composition_summary(self):
        with self._lock:
            total_ok = sum(self._comp_ok.values())
            total_in = sum(self._comp_inflight.values())
            total_committed = total_ok + total_in
            models = {}
            for mk, cap in self.model_caps.items():
                ok = self._comp_ok.get(mk, 0)
                infl = self._comp_inflight.get(mk, 0)
                share = (ok / total_ok) if total_ok > 0 else 0.0
                models[mk] = {
                    "ok": ok,
                    "in_flight": infl,
                    "share": round(share, 4),
                    "max_share": cap,
                    "capped": self._is_capped_locked(mk),
                }
            return {
                "enabled": self.comp_enabled,
                "total_ok": total_ok,
                "total_in_flight": total_in,
                "total_committed": total_committed,
                "models": models,
            }

    def telemetry(self):
        return [ep.snapshot() for ep in self.endpoints]

    def format_telemetry(self):
        parts = []
        for s in self.telemetry():
            parts.append(
                f"{s['id']}({s['cb']} {s['in_flight']}/{s['cur_limit']} "
                f"ok={s['ok']} 429={s['http_429']} to={s['timeouts']} "
                f"lat={s['lat_ewma_s']}s tps={s['tps_ewma']})"
            )
        if self.comp_enabled:
            cs = self.composition_summary()
            cparts = []
            for mk, info in cs["models"].items():
                flag = "*" if info["capped"] else ""
                cparts.append(f"{mk}={info['share']*100:.1f}%/{info['max_share']*100:.0f}%{flag}")
            parts.append("comp[" + ", ".join(cparts) + "]")
        return " | ".join(parts)
