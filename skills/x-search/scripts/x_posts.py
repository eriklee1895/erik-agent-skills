"""Normalize X Post, Note, Article, media and conversation data."""

import re
from urllib.parse import urlsplit

from x_api import Failure, FIELDS, window

HOSTS = {
    prefix + host
    for prefix in ("", "www.", "mobile.", "m.")
    for host in ("x.com", "twitter.com")
}


def target(raw):
    value = raw.strip()
    if re.fullmatch(r"[0-9]{1,19}", value):
        return "post", value
    try:
        u = urlsplit(value if "://" in value else "https://" + value)
        if u.scheme in ("http", "https") and u.netloc.lower() in HOSTS:
            m = re.fullmatch(
                r"/(?:[A-Za-z0-9_]+|i/web)/status(?:es)?/([0-9]{1,19})(?:/(?:photo|video)/[0-9]+)?/?",
                u.path,
            )
            if m:
                return "post", m[1]
            m = re.fullmatch(r"/i/article/([0-9]{1,19})/?", u.path)
            if m:
                return "article", m[1]
    except ValueError:
        pass
    raise Failure(
        "Expected an X/Twitter status URL, numeric post ID or x.com/i/article/ID."
    )


def media_object(m):
    out = {
        k: m[k]
        for k in (
            "media_key",
            "type",
            "url",
            "preview_image_url",
            "width",
            "height",
            "alt_text",
            "duration_ms",
        )
        if k in m
    }
    videos = sorted(
        (
            v
            for v in m.get("variants", [])
            if v.get("content_type") == "video/mp4" and v.get("url")
        ),
        key=lambda v: v.get("bit_rate", 0),
        reverse=True,
    )
    if videos:
        out.update(url=videos[0]["url"], variants=videos)
    return out


def normalized(t, includes=None, context=False):
    includes = includes or {}
    users = {u["id"]: u for u in includes.get("users", [])}
    user = users.get(t.get("author_id"), {})
    tid = t["id"]
    handle = user.get("username", "i")
    note = t.get("note_tweet") or {}
    article = t.get("article") or {}
    text = note.get("text") or t.get("text", "")
    caption = text
    kind = "note" if note.get("text") else "post"
    if article:
        kind = "article" if article.get("plain_text") else "article_preview"
        text = article.get("plain_text") or article.get("preview_text") or text
    original = text
    links = []
    for obj in (article, note, t):
        for ent in (obj.get("entities") or {}).get("urls", []):
            link = ent.get("unwound_url") or ent.get("expanded_url") or ent.get("url")
            if not link or not link.startswith(("https://", "http://")):
                continue
            if ent.get("url"):
                text = text.replace(ent["url"], link)
                caption = caption.replace(ent["url"], link)
            if not ent.get("media_key") and link not in links:
                links.append(link)
    media = {m["media_key"]: m for m in includes.get("media", []) if m.get("media_key")}
    keys = (t.get("attachments") or {}).get("media_keys", [])
    refs = t.get("referenced_tweets", [])
    post = dict(
        id=tid,
        url=f"https://x.com/{handle}/status/{tid}",
        author_id=t.get("author_id"),
        username=user.get("username"),
        name=user.get("name"),
        created_at=t.get("created_at"),
        conversation_id=t.get("conversation_id"),
        lang=t.get("lang"),
        kind=kind,
        title=article.get("title"),
        text=text,
        links=links,
        metrics=t.get("public_metrics", {}),
        media=[
            media_object(media[k])
            if k in media
            else {"media_key": k, "status": "unresolved"}
            for k in keys
        ],
        references=[dict(type=r["type"], id=r["id"]) for r in refs],
    )
    if text != original:
        post["original_text"] = original
    if article:
        if caption and caption != text:
            post["publishing_text"] = caption
        post["article_media_keys"] = list(
            dict.fromkeys(
                ([article["cover_media"]] if article.get("cover_media") else [])
                + article.get("media_entities", [])
            )
        )
        post["code_blocks"] = [
            x["code"]
            for x in article.get("entities", {}).get("code", [])
            if x.get("code") and x["code"] not in text
        ]
    if context:
        related = {p["id"]: p for p in includes.get("tweets", [])}
        for ref in post["references"]:
            if ref["id"] in related:
                ref["post"] = normalized(related[ref["id"]], includes)
            else:
                ref["status"] = "unavailable"
    return post


def article_matches(t, aid):
    # A link inside the Article body can point at a different Article.
    # Only the publishing Post's own URL entities can identify its Article.
    for entity in (t.get("entities") or {}).get("urls", []):
        for field in ("expanded_url", "unwound_url", "url"):
            link = entity.get(field)
            if not link:
                continue
            try:
                if target(link) == ("article", aid):
                    return True
            except Failure:
                continue
    return False


def resolve_article(client, aid):
    path = f"x.com/i/article/{aid}"
    found = client.search(f'url:"{path}" -is:retweet', 10, "relevancy", window("7d"))
    for t in found.get("data", []):
        if t.get("article") and article_matches(t, aid):
            return normalized(t)
    raise Failure(
        "Could not match the Article to a recent publishing post. Use its /status/ URL."
    )


def read(client, args):
    targets = []
    resolved = {}
    article_posts = {}
    for i, raw in enumerate(args.urls, 1):
        row = {"input_index": i}
        targets.append(row)
        try:
            kind, tid = target(raw)
            if kind == "article":
                if tid not in resolved:
                    try:
                        candidate = resolve_article(client, tid)
                    except Failure as exc:
                        resolved[tid] = (None, str(exc))
                    else:
                        article_posts[candidate["id"]] = candidate
                        resolved[tid] = (candidate["id"], None)
                tid, error = resolved[tid]
                if error:
                    raise Failure(error)
            row["id"] = tid
        except Failure as e:
            row["error"] = str(e)
    ids = list(dict.fromkeys(row["id"] for row in targets if "id" in row))
    posts = {}
    errors = {}
    while ids:
        n = min(100, max(1, (client.budget - client.spent) // 65))
        batch, ids = ids[:n], ids[n:]
        try:
            response = client.lookup(batch)
        except Failure as e:
            for tid in batch + ids:
                if tid in article_posts:
                    posts[tid] = article_posts[tid]
                    client.warnings.append(
                        f"Post {tid}: using search result without expansions. {e}"
                    )
                else:
                    errors[tid] = str(e)
            break
        for t in response.get("data", []):
            posts[t["id"]] = normalized(t, response.get("includes"), True)
        for e in response.get("errors", []):
            errors[e.get("resource_id")] = e.get("title", "Unavailable")
    for row in targets:
        if "id" in row and row["id"] not in posts:
            row["error"] = errors.get(row["id"], "Post unavailable")
        if row.get("error"):
            client.warnings.append(f"Input {row['input_index']}: {row['error']}")
    ordered = [
        posts[k] for k in dict.fromkeys(r.get("id") for r in targets) if k in posts
    ]
    result = {"inputs": targets, "posts": ordered}
    if ordered and (args.thread or args.discussion):
        result.update(conversation(client, ordered[0], args.discussion, args.limit))
    return result


def connected_thread(items, selected):
    """Split the selected self-reply chain from replies to missing/other users."""
    adjacent = {tid: set() for tid in items}
    for tid, post in items.items():
        for ref in post["references"]:
            parent = ref["id"]
            if ref["type"] == "replied_to" and parent in items:
                adjacent[tid].add(parent)
                adjacent[parent].add(tid)
    seen = set()
    pending = [selected]
    while pending:
        tid = pending.pop()
        if tid not in seen:
            seen.add(tid)
            pending.extend(adjacent[tid] - seen)
    ordered = sorted(items, key=int)
    return (
        [items[k] for k in ordered if k in seen],
        [items[k] for k in ordered if k not in seen],
    )


def thread_graph(posts, root):
    # A self-reply is a thread edge. Missing ancestors stay visible as gaps.
    children = {}
    for post in posts:
        parent = next(
            (r["id"] for r in post["references"] if r["type"] == "replied_to"), None
        )
        if parent:
            children.setdefault(parent, []).append(post["id"])
    ids = {t["id"] for t in posts}
    return {
        "branches": {k: v for k, v in children.items() if len(v) > 1},
        "missing_parent_ids": sorted(set(children) - ids),
        "root_present": root in ids,
    }


def conversation(client, post, discussion, limit):
    root = post["conversation_id"] or post["id"]
    author = post["author_id"]
    dates = window("7d")
    result = {"conversation_window": dates}
    client.warnings.append(
        "Recent conversation sample only. Missing, older or unindexed replies may exist."
    )
    samples = [
        (
            "thread",
            f"conversation_id:{root} from:{post['username'] or author} -is:retweet",
            "recency",
        )
    ]
    if discussion:
        samples.append(
            ("replies", f"conversation_id:{root} is:reply -is:retweet", "relevancy")
        )
    for label, q, sort in samples:
        try:
            rows = client.search(q, limit, sort, dates).get("data", [])
        except Failure as e:
            client.warnings.append(f"{label}: {e}")
            break
        if label == "thread":
            authors = {
                "users": [
                    {
                        "id": author,
                        "name": post["name"],
                        "username": post["username"] or "i",
                    }
                ]
            }
            items = {
                t["id"]: normalized(t, authors)
                for t in rows
                if t.get("author_id") == author
            }
            for ref in post["references"]:
                p = ref.get("post")
                if ref["type"] == "replied_to" and p and p["author_id"] == author:
                    items[p["id"]] = p
            items[post["id"]] = post
            result["thread"], fragments = connected_thread(items, post["id"])
            result["thread_graph"] = thread_graph(result["thread"], root)
            if fragments:
                result["other_author_posts"] = fragments
                client.warnings.append(
                    "Other author posts have no confirmed self-reply path to the selected post."
                )
        else:
            result[label] = [
                normalized(t) for t in rows if t.get("author_id") != author
            ]
    if discussion and not client.stopped:
        try:
            quotes = client.get(
                f"tweets/{post['id']}/quote_tweets",
                {"tweet.fields": FIELDS, "max_results": limit},
                5 * limit,
            )
            result["quotes"] = [normalized(t) for t in quotes.get("data", [])]
        except Failure as e:
            client.warnings.append(f"quotes: {e}")
    return result
