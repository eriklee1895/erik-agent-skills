"""Bounded recent search, source grouping, activity comparisons and regional trends."""

from datetime import datetime, timedelta
import math
import re
from urllib.parse import urlsplit

from x_api import Failure, duration, now, stamp, window
from x_posts import normalized

TOPICS = {
    "models": '("open weights" OR "new model" OR "LLM" OR "大模型" OR "模型发布" OR "reasoning model" OR "开源模型")',
    "agents": '("AI agent" OR "coding agent" OR "Claude Code" OR "Codex" OR "Agent SDK" OR "智能体" OR "Agent 工程")',
    "coding": '("coding agent" OR "Claude Code" OR "Codex CLI" OR "AI coding" OR "Cursor IDE" OR "AI 编程")',
    "video": '("AI video" OR "video generation" OR "Seedance" OR "Kling AI" OR "text to video" OR "视频生成" OR "AI 视频")',
    "image": '("image generation" OR "image editing" OR "text to image" OR "AI 生图" OR "图像生成")',
    "opensource": '(github OR "open source" OR 开源) (LLM OR agent OR AI OR 大模型)',
    "research": "(arxiv OR paper OR benchmark OR 论文) (LLM OR multimodal OR agent OR 大模型)",
    "products": '("launching" OR "we built" OR 上线 OR 发布) (AI OR agent OR LLM OR 智能体)',
}
REGIONS = {
    "WORLD": 1,
    "US": 23424977,
    "GB": 23424975,
    "JP": 23424856,
    "CA": 23424775,
    "IN": 23424848,
    "KR": 23424868,
    "SG": 23424948,
    "AU": 23424748,
}


PUBLISHERS = (
    "OpenAI AnthropicAI GoogleDeepMind karpathy sama deepseek_ai huggingface "
    "OpenAIDevs claudeai Alibaba_Qwen cursor_ai vercel GoogleAI xai "
    "MistralAI MetaAI AIatMeta Kling_ai LumaLabsAI runwayml"
).split()


def plans(topic, mode):
    if topic == "ai":
        routes = [
            ("publishers", "(" + " OR ".join("from:" + u for u in PUBLISHERS) + ")"),
            (
                "releases",
                '("open source" OR introducing OR "we released" OR "we built" OR "open weights" OR 开源 OR 发布) (LLM OR model OR agents OR AI OR 大模型)',
            ),
            ("agents", TOPICS["agents"]),
            (
                "multimodal",
                f'({TOPICS["video"]} OR multimodal OR "image generation" OR 多模态)',
            ),
        ]
        if mode == "quick":
            return [
                (
                    "ai",
                    '(LLM OR "AI agent" OR "coding agent" OR "AI video" OR 大模型 OR 智能体)',
                    "relevancy",
                    10,
                )
            ]
        return [
            (key, q, "relevancy", 25 if mode == "deep" else 10) for key, q in routes
        ]
    q = TOPICS.get(topic, topic)
    n = 50 if mode == "deep" else 10
    return [
        (topic, q, s, n)
        for s in (["relevancy"] if mode == "quick" else ["relevancy", "recency"])
    ]


def filtered(q, args):
    return (
        f"({q})"
        + (" has:videos" if args.has_video else "")
        + (f" lang:{args.lang}" if args.lang else "")
    )


def search(client, args):
    dates = window(args.since)
    q = args.query
    if args.has_video or args.lang:
        q = filtered(q, args)
    data = client.search(q, args.limit, args.sort, dates)
    return {
        "query": q,
        "window": dates,
        "sort": args.sort,
        "posts": [normalized(t) for t in data.get("data", [])[: args.limit]],
        "more": bool(data.get("meta", {}).get("next_token")),
    }


def score(post, when):
    m = post["metrics"]
    likes, shares, quotes, saves, replies = [
        m.get(k + "_count") or 0
        for k in ("like", "retweet", "quote", "bookmark", "reply")
    ]
    age = 24
    if post["created_at"]:
        age = max(
            0,
            (
                when - datetime.fromisoformat(post["created_at"].replace("Z", "+00:00"))
            ).total_seconds()
            / 3600,
        )
    activity = likes + 3 * shares + 2 * quotes + 2 * saves + 0.25 * replies
    return round(math.log1p(activity) / (1 + age / 12) ** 0.5, 4)


def sources(post):
    yield "post:" + post["id"]
    for ref in post["references"]:
        if ref["type"] in ("quoted", "retweeted"):
            yield "post:" + ref["id"]
    # Collapse repeated launch updates by the same account for a named version.
    headline = (post["title"] or post["text"])[:100]
    m = re.search(
        r"(?i)\b([a-z][a-z0-9]*(?:-[a-z]+)*[- ]v?[0-9]+(?:\.[0-9]+)+(?:-[a-z0-9]+)?)\b",
        headline,
    )
    if m and post["author_id"]:
        yield f"version:{post['author_id']}:" + m[1].lower()
    links = []
    for link in post["links"]:
        try:
            u = urlsplit(link)
        except ValueError:
            continue
        path = u.path.strip("/").removesuffix(".git")
        if u.hostname in ("github.com", "www.github.com") and len(path.split("/")) == 2:
            links.append("repo:" + path.lower())
        if u.hostname == "arxiv.org" and path.startswith(("abs/", "pdf/")):
            links.append("paper:" + path.split("/")[-1].removesuffix(".pdf"))
    # A roundup with many repositories should not join unrelated projects.
    if len(set(links)) == 1:
        yield links[0]


def group(posts, top, when):
    groups = []
    keys_by_id = {}
    for p in posts:
        p["score"] = score(p, when)
        keys_by_id[p["id"]] = list(sources(p))
        keys = set(keys_by_id[p["id"]])
        items = [p]
        for prior, rows in groups[:]:
            if keys & prior:
                groups.remove((prior, rows))
                keys.update(prior)
                items.extend(rows)
        groups.append((keys, items))
    buckets = []
    for keys, items in groups:
        items.sort(key=lambda p: p["score"], reverse=True)
        shared = sorted(
            k for k in keys if sum(k in keys_by_id[t["id"]] for t in items) > 1
        )
        label = shared[0] if shared else keys_by_id[items[0]["id"]][-1]
        buckets.append({"source": label, "lead": items[0], "related": items[1:]})
    buckets.sort(key=lambda g: g["lead"]["score"], reverse=True)
    # Preserve a place for each route where the requested shortlist allows it.
    selected = []
    seen = set()
    if top >= len({p["route"] for p in posts}):
        for b in buckets:
            if b["lead"]["route"] not in seen:
                selected.append(b)
                seen.add(b["lead"]["route"])
    selected.extend(b for b in buckets if b not in selected)
    return sorted(selected[:top], key=lambda b: b["lead"]["score"], reverse=True), len(
        buckets
    )


def discover(client, args):
    routes = plans(args.topic, args.mode)
    dates = window(args.since)
    posts = {}
    signals = []
    for key, q, order, n in routes:
        query = filtered(q, args) + " -is:retweet -is:reply"
        try:
            rows = client.search(query, n, order, dates).get("data", [])
        except Failure as e:
            if not signals:
                raise
            client.warnings.append(f"{key}: {e}")
            break
        signals.append(
            {"route": key, "query": query, "sort": order, "count": len(rows)}
        )
        for t in rows:
            if t["id"] not in posts:
                posts[t["id"]] = dict(normalized(t), route=key)
    groups, count = group(list(posts.values()), args.top, now())
    return {
        "topic": args.topic,
        "window": dates,
        "searches": signals,
        "unique_posts": len(posts),
        "source_groups": count,
        "groups": groups,
    }


def compare(buckets, start, end, step):
    slots = {}
    for row in buckets:
        a, b = [
            datetime.fromisoformat(row[k].replace("Z", "+00:00"))
            for k in ("start", "end")
        ]
        if b - a == step and start <= a < b <= end:
            slots[a] = row["tweet_count"]
    n = int((end - start) / step) // 2
    points = [end - i * step for i in range(2 * n, 0, -1)]
    if not n or not all(p in slots for p in points):
        return None
    prev = sum(slots[p] for p in points[:n])
    curr = sum(slots[p] for p in points[n:])
    return {
        "start": stamp(points[0]),
        "boundary": stamp(points[n]),
        "end": stamp(end),
        "previous": prev,
        "current": curr,
        "change": curr - prev,
        "change_pct": round((curr - prev) * 100 / prev, 2) if prev else None,
    }


def counts(client, args):
    span = duration(args.since)
    step = {
        "minute": timedelta(minutes=1),
        "hour": timedelta(hours=1),
        "day": timedelta(days=1),
    }[args.interval]
    if span < 2 * step or span > 1440 * step:
        raise Failure("Select 2–1440 buckets, e.g. --since 48h --interval hour.")
    end = now() - timedelta(seconds=30)
    end = end - timedelta(seconds=end.timestamp() % step.total_seconds())
    start = max(end - span, now() - timedelta(days=7) + timedelta(seconds=60))
    bounds = {"start_time": stamp(start), "end_time": stamp(end)}
    response = client.get(
        "tweets/counts/recent",
        dict(query=args.query, granularity=args.interval, **bounds),
        5,
    )
    rows = response.get("data", [])
    delta = compare(rows, start, end, step)
    if delta is None:
        client.warnings.append(
            "No comparison available for two contiguous windows of complete buckets."
        )
    return {
        "query": args.query,
        "window": bounds,
        "interval": args.interval,
        "buckets": rows,
        "comparison": delta,
    }


def trends(client, args):
    woeid = args.woeid or REGIONS[args.country]
    data = client.get(
        f"trends/by/woeid/{woeid}",
        {"max_trends": args.limit, "trend.fields": "trend_name,tweet_count"},
        10,
    )
    return {
        "location": data.get("meta", {}).get("location", {"woeid": woeid}),
        "trends": data.get("data", []),
    }
