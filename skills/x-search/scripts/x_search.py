#!/usr/bin/env python3
"""Read public X posts and discover recent discussions."""

import argparse
import json
import sys

from x_api import Client, Failure, now, stamp, usd
from x_discover import REGIONS, TOPICS, counts, discover, search, trends
from x_posts import read


def bounded(lo, hi):
    def convert(text):
        i = int(text)
        if not lo <= i <= hi:
            raise argparse.ArgumentTypeError(f"expected {lo}..{hi}")
        return i

    return convert


def parser():
    cli = argparse.ArgumentParser(description=__doc__, prog="x-search")
    subs = cli.add_subparsers(dest="command", required=True)

    def command(fn, help_text):
        p = subs.add_parser(fn.__name__, help=help_text, description=help_text)
        p.set_defaults(run=fn)
        p.add_argument("--json", action="store_true", help="structured output")
        p.add_argument(
            "--budget",
            type=usd,
            default=500,
            metavar="USD",
            help="per invocation, default 0.50",
        )
        return p

    p = command(read, "Read one or more status URLs or post IDs in input order.")
    p.add_argument("urls", nargs="+")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--thread", action="store_true", help="sample recent author replies")
    g.add_argument(
        "--discussion",
        action="store_true",
        help="also sample recent conversation replies and quotes",
    )
    p.add_argument(
        "--limit",
        type=bounded(10, 100),
        default=10,
        help="per conversation query, 10..100",
    )
    p.add_argument(
        "--media", action="store_true", help="show all MP4 variants in Markdown"
    )
    for fn, desc in (
        (search, "Find recent posts matching X query syntax."),
        (discover, "Rank recent candidates across topics or for a custom query."),
    ):
        p = command(fn, desc)
        if fn is search:
            p.add_argument("query")
            p.add_argument(
                "--sort", choices=["recency", "relevancy"], default="relevancy"
            )
            p.add_argument(
                "--limit",
                type=bounded(1, 100),
                default=10,
                help="1..100 (requests at least 10)",
            )
        else:
            p.add_argument(
                "topic",
                nargs="?",
                default="ai",
                help="ai, " + ", ".join(TOPICS) + " or custom X query",
            )
            p.add_argument(
                "--mode", choices=["quick", "standard", "deep"], default="standard"
            )
            p.add_argument(
                "--top",
                type=bounded(1, 100),
                default=10,
                help="source groups shown, not a billing limit",
            )
        p.add_argument("--since", default="24h", help="duration through now, up to 7d")
        p.add_argument("--has-video", action="store_true")
        p.add_argument("--lang", help="language code, e.g. en or zh")
    p = command(counts, "Count matching posts and compare equal complete periods.")
    p.add_argument("query")
    p.add_argument("--since", default="48h")
    p.add_argument("--interval", choices=["minute", "hour", "day"], default="hour")
    p = command(trends, "Show X regional trends.")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--country", type=str.upper, choices=REGIONS, default="WORLD")
    g.add_argument("--woeid", type=bounded(1, 2**32 - 1))
    p.add_argument("--limit", type=bounded(1, 50), default=20)
    return cli


def render_post(p, full=False, variants=False):
    user = "@" + p["username"] if p["username"] else "author " + str(p["author_id"])
    meta = " · ".join(
        str(x)
        for x in [p.get("name"), user, p["created_at"], p.get("route"), p["kind"]]
        if x
    )
    lines = [f"**{meta}**  {p['url']}"]
    if p.get("publishing_text"):
        lines.append("Publishing post · " + p["publishing_text"])
    if p["title"]:
        lines.append(p["title"])
    text = p["text"]
    lines.append(text if full or len(text) <= 400 else text[:400] + "… [excerpt]")
    if p["kind"] == "article_preview":
        lines.append("⚠ Article body unavailable.")
    if full:
        for code in p.get("code_blocks", []):
            lines.append("\n    " + code.replace("\n", "\n    "))
        for link in p["links"]:
            if link not in text:
                lines.append("- " + link)
        if p.get("article_media_keys"):
            lines.append(f"Article media keys only ({len(p['article_media_keys'])}).")
    metrics = p["metrics"]
    lines.append(
        " · ".join(
            f"{k} {metrics[k + '_count']}"
            for k in ("like", "retweet", "quote", "reply", "bookmark", "impression")
            if k + "_count" in metrics
        )
    )
    for m in p["media"]:
        if "status" in m:
            if full:
                lines.append("Unresolved media " + m["media_key"])
            continue
        lines.append(
            "- "
            + " · ".join(
                (str(m[k]) + " ms" if k == "duration_ms" else str(m[k]))
                for k in ("type", "url", "duration_ms", "preview_image_url", "alt_text")
                if m.get(k)
            )
        )
        if variants:
            lines.extend(
                f"  - {v.get('bit_rate', '?')} bps {v['url']}"
                for v in m.get("variants", [])
            )
    for ref in p["references"]:
        if "post" in ref:
            lines.extend(
                ["\n### " + ref["type"], render_post(ref["post"], full, variants)]
            )
        else:
            lines.append(
                f"{ref['type']} https://x.com/i/status/{ref['id']} ({ref.get('status', 'not expanded')})"
            )
    return "\n".join(lines)


def markdown(result, args):
    out = ["# X · " + args.command + " · " + result["retrieved_at"]]
    if "window" in result:
        w = result["window"]
        out.append(f"{w['start_time']} → {w['end_time']}")
    if "query" in result:
        out.append(result["query"])
    if "groups" in result:
        out.append(
            f"{result['unique_posts']} unique posts · {result['source_groups']} source groups · ranked sample"
        )
        for i, g in enumerate(result["groups"], 1):
            out.extend([f"## {i}. {g['source']}", render_post(g["lead"])])
            for item in g["related"]:
                out.append("Related · " + render_post(item))
    for key in ("posts", "thread", "other_author_posts", "replies", "quotes"):
        if result.get(key):
            out.append("## " + key.replace("_", " "))
            for post in result[key]:
                if key == "thread" and post["id"] == result["posts"][0]["id"]:
                    out.append("↳ Selected post above · " + post["url"])
                else:
                    out.append(
                        render_post(
                            post,
                            args.command == "read" and key in ("posts", "thread"),
                            getattr(args, "media", False),
                        )
                    )
    if "thread_graph" in result:
        out.append("Thread structure · " + json.dumps(result["thread_graph"]))
    if "buckets" in result:
        d = result["comparison"]
        if d:
            pct = f" ({d['change_pct']:+}%)" if d["change_pct"] is not None else ""
            out.append(
                f"{d['start']} → {d['boundary']} → {d['end']}\n{d['previous']} → {d['current']} ({d['change']:+}){pct}"
            )
        out.extend(f"- {r['start']} · {r['tweet_count']}" for r in result["buckets"])
    if "trends" in result:
        out.append(
            str(
                result["location"].get(
                    "name", result["location"].get("woeid", "unknown")
                )
            )
        )
        out.extend(
            f"- {t['trend_name']} · {t.get('tweet_count', '—')}"
            for t in result["trends"]
        )
    if result.get("posts") == [] or result.get("trends") == []:
        out.append("No results.")
    out.extend("⚠ " + w for w in result["warnings"])
    if result.get("error"):
        out.append("Error · " + result["error"])
    u = result["usage"]
    out.append(
        f"{u['requests']} requests · estimated USD {u['estimated_usd']:.3f} before deduplication · budget {u['budget_usd']:.3f}"
    )
    return "\n\n".join(out)


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    if (
        args.command == "read"
        and (args.thread or args.discussion)
        and len(args.urls) != 1
    ):
        cli.error("Conversation sampling takes one URL.")
    client = Client(args.budget)
    try:
        result = args.run(client, args)
        if args.command == "read" and not result["posts"]:
            result["error"] = "No input posts available."
    except Failure as e:
        result = {"error": str(e)}
    result.update(
        command=args.command,
        retrieved_at=stamp(now()),
        usage=client.report(),
        warnings=client.warnings,
    )
    print(
        json.dumps(result, ensure_ascii=False) if args.json else markdown(result, args)
    )
    return 1 if result.get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
