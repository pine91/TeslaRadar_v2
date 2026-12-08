"""Rank evidence and report dated headlines with deterministic citations."""
import re
import unicodedata
from collections import Counter
from datetime import datetime
from urllib.parse import urlsplit


def terms(text):
    return set(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def hybrid_order(rows, semantic_ids, query):
    query_terms = terms(query)
    lexical = []
    for key, item in rows.items():
        title = terms(item["title"])
        context = terms(item["category"] + " " + item.get("summary", ""))
        score = 2 * len(query_terms & title) + len(query_terms & context)
        if score:
            lexical.append((key, score))
    scores = Counter()
    for ranking in (semantic_ids, [key for key, _ in sorted(lexical, key=lambda item: -item[1])]):
        for position, key in enumerate(ranking, 1):
            if key in rows:
                scores[key] += 1 / (20 + position)
    return [key for key, _ in scores.most_common()]


def timestamp(value):
    try:
        stamp = datetime.fromisoformat(value)
        return stamp if stamp.tzinfo else None
    except (TypeError, ValueError):
        return None


def valid_url(value):
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(url.hostname) and not re.search(r"[\s<>]", value)
    except ValueError:
        return False


TOPIC_ANCHORS = {
    "미국 정책": r"\b(?:u\.?s\.?|united states|american|congress|white house|ustr|irs|washington)\b",
    "EU 정책": r"\b(?:eu|european|europe|brussels)\b",
    "중국 정책": r"\b(?:china|chinese|beijing|pboc)\b",
    "Tesla": r"\b(?:tesla|tsla)\b",
}


def matches_topic(row):
    anchor = TOPIC_ANCHORS.get(row["category"])
    return row.get("official") or not anchor or bool(re.search(anchor, row["title"], re.I))


def digest(sources, window, korean):
    start, end = (timestamp(window.get(key)) for key in ("start", "end"))
    heading = "## 최근 24시간 자료" if korean else "## Evidence from the past 24 hours"
    lead = ("원제목을 출처와 함께 표시합니다. 정책의 시행 여부와 주가 영향은 별도 근거로 확인해야 합니다."
            if korean else "These attributed headlines are leads. Policy implementation and stock impact require separate evidence.")
    lines = [heading, "", lead, ""]
    seen = set()
    for i, row in enumerate(sources, 1):
        published = timestamp(row.get("published"))
        if not (start and end and published and start <= published <= end and valid_url(row["url"])):
            continue
        category = row["category"]
        if category in seen:
            continue
        seen.add(category)
        title = " ".join(row["title"].split())
        title = re.sub(r"([\\`*{}\[\]<>_!])", lambda m: "\\" + m[0], title)
        lines.append(f"- **{category}** · {published.isoformat()} · {title} [S{i}]")
    if not seen:
        lines.append("관측 구간의 자료가 확인되지 않았습니다." if korean else "No dated source was validated in the observation window.")
    return "\n".join(lines)
