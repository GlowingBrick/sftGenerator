"""Multi-token / multi-provider load-balancing scheduler with non-blocking failover.
Never reads or logs secret values beyond reading env vars to build EndpointState objects.
"""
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


class MultiTokenScheduler:
    def __init__(self, endpoints):
        if not endpoints:
            raise ValueError("MultiTokenScheduler requires at least one endpoint")
        self.endpoints = list(endpoints)
        self._lock = threading.Lock()
        self._rr = 0

    @classmethod
    def from_config(cls, config_dict, allow_missing_keys=False):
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
                    )
                )
        if not endpoints:
            raise RuntimeError("No active endpoints configured (check API key env vars and enabled flags)")
        return cls(endpoints)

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
        """Non-blocking weighted least-in-flight selection.
        Tries preferred (provider/model) first; if none immediately available and
        allow_failover=True, falls back immediately to any healthy endpoint for `role`.
        Returns EndpointState (with slot reserved) or None.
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
            # Rotate tie-breaking deterministically so equal-score keys share load evenly
            with self._lock:
                start = self._rr % len(cands)
                self._rr += 1
            ordered = cands[start:] + cands[:start]
            ordered.sort(key=lambda ep: ep.load_score())
            for ep in ordered:
                if ep.try_acquire(now=now):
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
        return max(0.01, min(ep.next_available_in(now=now) for ep in cands))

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
        return " | ".join(parts)
