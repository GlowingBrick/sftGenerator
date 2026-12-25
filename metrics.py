"""Lightweight quality metrics for chat-lab outputs (eyeballing still rules)."""
import re
from collections import Counter

ASSIST_PATTERNS = [
    r"首先|其次|最后|总的来说|综上所述|希望.*帮助|如果你需要|我可以帮你|你可以尝试|建议你",
    r"(^|\n)\s*(#{1,6}\s|\d+[.、)]\s|[-*]\s)",
    r"\*\*",
    r"Here(?:'s| is) |Step \d|Let me know if|I hope this helps|I'd be happy to",
]
_ASSIST_RE = [re.compile(p, re.I) for p in ASSIST_PATTERNS]


def has_assistant_smell(text):
    t = text or ""
    return any(r.search(t) for r in _ASSIST_RE)


def detect_lang(text):
    text = text or ""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    lat = len(re.findall(r"[A-Za-z]", text))
    if cjk >= 3 and cjk * 2 >= lat:
        return "zh"
    if lat >= 8 and lat > cjk * 2:
        return "en"
    return None


def summarize(records):
    by_strat = {}
    for r in records:
        by_strat.setdefault(r["strategy"], []).append(r)
    out = {}
    for strat, rows in by_strat.items():
        texts = [r["text"] for r in rows if not r.get("error")]
        lens = sorted(len(t) for t in texts)
        n = len(texts) or 1
        med = lens[len(lens) // 2] if lens else 0
        gt60 = sum(x > 60 for x in lens)
        assist = sum(has_assistant_smell(t) for t in texts)
        lang_bad = sum(
            bool(detect_lang(t) and detect_lang(t) != r["lang"])
            for r, t in zip(rows, texts)
            if not r.get("error")
        )
        # 4-gram repetition monitor (Chinese chars / non-space)
        ng = Counter()
        total_ng = 0
        openers = set()
        for t in texts:
            s = re.sub(r"\s+", "", t)
            if s:
                openers.add(s[:3])
            seen = set()
            for i in range(max(0, len(s) - 3)):
                g = s[i : i + 4]
                total_ng += 1
                if g not in seen:
                    seen.add(g)
                    ng[g] += 1
        top_ng = [(g, c) for g, c in ng.most_common(5) if c >= 2]
        distinct_4 = round(len(ng) / total_ng, 3) if total_ng else 0.0
        uniq_opener_pct = round(100 * len(openers) / n, 1)
        out[strat] = {
            "n": len(rows),
            "errors": sum(bool(r.get("error")) for r in rows),
            "median_chars": med,
            "gt60_pct": round(100 * gt60 / n, 1),
            "assistant_smell_pct": round(100 * assist / n, 1),
            "lang_mismatch": lang_bad,
            "distinct_4": distinct_4,
            "uniq_opener_pct": uniq_opener_pct,
            "top_4grams": top_ng,
        }
    return out
