"""Offline contract tests. No credentials or access to X required."""

import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from x_api import Client, Failure, NoRedirect, stamp, usd, window
from x_discover import compare, group, score
from x_posts import normalized, target, thread_graph
from x_search import main, parser, render_post


def post(i="123", **changes):
    return dict(
        {
            "id": i,
            "text": "small",
            "author_id": "u",
            "created_at": "2026-12-30T10:00:00Z",
            "conversation_id": "123",
        },
        **changes,
    )


def linked(link):
    return {"urls": [{"url": "https://t.co/s", "expanded_url": link}]}


def invoke(argv, *fixtures, budget=500):
    client = Client(budget, Mock(side_effect=fixtures))
    args = parser().parse_args(argv.split())
    result = args.run(client, args)
    return result, client


class ReadTests(unittest.TestCase):
    def test_urls(self):
        for url in (
            "123",
            "https://x.com/user/status/123?x=0",
            "twitter.com/i/web/status/123",
            "mobile.twitter.com/a/status/123/photo/2",
            "http://www.x.com/i/status/123/video/1",
            "x.com/i/status/123#abc",
        ):
            self.assertEqual(target(url), ("post", "123"))
        self.assertEqual(target("x.com/i/article/456"), ("article", "456"))
        for url in (
            "x.com.evil.org/user/status/123",
            "https://x.com@bad.org/a/status/123",
            "file:///123",
            "x.com/abc",
            "x.com/a/status/123abc",
        ):
            with self.assertRaises(Failure):
                target(url)

    def test_full_note_and_context(self):
        body = "long " * 200 + "https://t.co/s"
        t = post(
            note_tweet={
                "text": body,
                "entities": linked("https://github.com/test/repo"),
            },
            referenced_tweets=[
                {"type": "quoted", "id": "88"},
                {"type": "replied_to", "id": "77"},
            ],
        )
        quote = post(
            "88",
            article={
                "title": "Story",
                "plain_text": "end",
                "preview_text": "preview",
                "entities": {"code": [{"code": "print(1)"}]},
            },
            author_id="v",
        )
        includes = {
            "tweets": [quote],
            "users": [
                {"id": "u", "username": "first"},
                {"id": "v", "username": "second"},
            ],
        }
        p = normalized(t, includes, True)
        self.assertEqual(p["original_text"], body)
        self.assertTrue(p["text"].endswith("https://github.com/test/repo"))
        self.assertEqual(p["url"], "https://x.com/first/status/123")
        q = p["references"][0]["post"]
        self.assertEqual(
            (q["username"], q["kind"], q["text"], q["code_blocks"]),
            ("second", "article", "end", ["print(1)"]),
        )
        self.assertEqual(p["references"][1]["status"], "unavailable")
        self.assertEqual(
            normalized(post(article={"preview_text": "teaser"}))["kind"],
            "article_preview",
        )

    def test_article_keeps_caption(self):
        row = normalized(
            post(text="We withdraw the claim", article={"plain_text": "Our model won."})
        )
        self.assertIn("withdraw", row["publishing_text"])
        self.assertIn("withdraw", render_post(row, True))
        self.assertIn("won", render_post(row, True))

    def test_direct_article_exact_match(self):
        wrong = post(
            "1", article={"title": "X"}, entities=linked("https://x.com/i/article/1234")
        )
        right = post(
            "2",
            article={"plain_text": "ok"},
            entities=linked("https://x.com/i/article/123"),
        )
        r, c = invoke(
            "read x.com/i/article/123 x.com/i/article/123",
            {"data": [wrong, right]},
            {"data": [right]},
        )
        self.assertEqual(c.transport.call_count, 2)
        self.assertEqual(r["posts"][0]["id"], "2")
        r, c = invoke("read x.com/i/article/123", {"data": [wrong]})
        self.assertIn("error", r["inputs"][0])
        self.assertEqual(c.transport.call_count, 1)

    def test_article_body_link_does_not_select_another_article(self):
        link = linked("https://x.com/i/article/123")
        wrong = post(
            "1",
            article={"plain_text": "unrelated", "entities": link},
            entities=linked("https://x.com/i/article/999"),
        )
        right = post("2", article={"plain_text": "target"}, entities=link)
        result, c = invoke(
            "read x.com/i/article/123", {"data": [wrong, right]}, {"data": [right]}
        )
        self.assertEqual(c.transport.call_args.args[1]["ids"], "2")
        self.assertEqual(result["posts"][0]["text"], "target")

    def test_article_keeps_search_text_on_budget_limit(self):
        right = post(
            "2",
            article={"plain_text": "target"},
            entities=linked("https://x.com/i/article/123"),
        )
        result, c = invoke("read x.com/i/article/123", {"data": [right]}, budget=50)
        self.assertEqual(result["posts"][0]["text"], "target")
        self.assertEqual(c.transport.call_count, 1)
        self.assertIn("without expansions", c.warnings[0])

    def test_missing_article_search_is_not_repeated(self):
        result, c = invoke("read x.com/i/article/123 x.com/i/article/123", {})
        self.assertEqual(c.transport.call_count, 1)
        self.assertEqual(len(result["inputs"]), 2)
        self.assertTrue(all("error" in row for row in result["inputs"]))

    def test_media_best_mp4(self):
        m = {
            "media_key": "m",
            "variants": [
                {"content_type": "video/mp4", "bit_rate": n, "url": str(n)}
                for n in [50, 100, 20]
            ]
            + [{"content_type": "application/x-mpegURL", "url": "skip"}],
        }
        p = normalized(
            post(attachments={"media_keys": ["m", "missing"]}), {"media": [m]}
        )
        self.assertEqual(p["media"][0]["url"], "100")
        self.assertEqual(len(p["media"][0]["variants"]), 3)
        self.assertEqual(p["media"][1]["status"], "unresolved")

    def test_partial_batch(self):
        r, c = invoke(
            "read 2 1 2 bad 3",
            {
                "data": [post("1"), post("2")],
                "errors": [{"resource_id": "3", "title": "gone"}],
            },
        )
        self.assertEqual(c.transport.call_args.args[1]["ids"], "2,1,3")
        self.assertEqual([p["id"] for p in r["posts"]], ["2", "1"])
        self.assertEqual(r["inputs"][4]["error"], "gone")
        self.assertEqual(len(r["inputs"]), 5)

    def test_conversation(self):
        t = post()
        reply = post("124", referenced_tweets=[{"type": "replied_to", "id": "123"}])
        other = post("125", author_id="other")
        r, c = invoke(
            "read 123 --discussion",
            {"data": [t], "includes": {"users": [{"username": "person", "id": "u"}]}},
            {"data": [reply, other]},
            {"data": [other, reply]},
            {"data": [post("888")]},
        )
        self.assertEqual([p["id"] for p in r["thread"]], ["123", "124"])
        self.assertEqual(r["thread"][1]["username"], "person")
        self.assertEqual([p["id"] for p in r["replies"]], ["125"])
        self.assertEqual(r["quotes"][0]["id"], "888")
        self.assertIn("from:person", c.transport.call_args_list[1].args[1]["query"])

    def test_thread_from_middle_separates_disconnected_replies(self):
        def reply(tid, parent):
            return post(tid, referenced_tweets=[{"type": "replied_to", "id": parent}])

        selected = reply("124", "123")
        result, _ = invoke(
            "read 124 --thread",
            {"data": [selected], "includes": {"tweets": [post()]}},
            {"data": [reply("126", "125"), reply("128", "127"), reply("125", "124")]},
        )
        self.assertEqual(
            [p["id"] for p in result["thread"]], ["123", "124", "125", "126"]
        )
        self.assertEqual([p["id"] for p in result["other_author_posts"]], ["128"])

    def test_forks_and_gaps(self):
        rows = [
            normalized(post(i, referenced_tweets=[{"id": "7", "type": "replied_to"}]))
            for i in ["8", "9"]
        ]
        self.assertEqual(
            thread_graph(rows, "1"),
            {
                "branches": {"7": ["8", "9"]},
                "missing_parent_ids": ["7"],
                "root_present": False,
            },
        )


class DiscoveryTests(unittest.TestCase):
    def test_group_and_coverage(self):
        a = post("1", text="Introducing Model-3.5", public_metrics={"like_count": 500})
        b = post("2", text="Model-3.5 benchmark")
        q = post("3", author_id="v", referenced_tweets=[{"id": "2", "type": "quoted"}])
        r, c = invoke(
            "discover ai",
            {"data": [a, b]},
            {"data": [q, b]},
            {"data": [post("4")]},
            {"data": [post("5")]},
        )
        self.assertEqual(r["unique_posts"], 5)
        self.assertEqual(r["source_groups"], 3)
        self.assertEqual(len(r["groups"][0]["related"]), 2)
        self.assertEqual(r["groups"][0]["lead"]["id"], "1")
        self.assertTrue(
            all("expansions" not in call.args[1] for call in c.transport.call_args_list)
        )
        self.assertEqual(c.spent, 30)

    def test_patch_versions_are_separate(self):
        rows = [
            dict(normalized(post(str(i), text="Atlas " + version)), route="a")
            for i, version in enumerate(["1.0", "1.0.1", "1.0.2"])
        ]
        _, n = group(rows, 5, datetime.now(timezone.utc))
        self.assertEqual(n, 3)

    def test_repo_and_quotes(self):
        rows = [
            post("1", entities=linked("https://github.com/A/B/?s=1")),
            post("2", entities=linked("https://github.com/a/b")),
            post("3", referenced_tweets=[{"type": "quoted", "id": "1"}]),
        ]
        groups, n = group(
            [dict(normalized(t), route="test") for t in rows],
            5,
            datetime.now(timezone.utc),
        )
        self.assertEqual(n, 1)
        self.assertEqual(len(groups[0]["related"]), 2)

    def test_filtered(self):
        r, c = invoke("discover video --has-video --lang en", {}, {"data": [post()]})
        self.assertEqual([s["sort"] for s in r["searches"]], ["relevancy", "recency"])
        self.assertIn("has:videos lang:en", r["searches"][0]["query"])
        self.assertEqual(c.spent, 5)

    def test_age(self):
        t = normalized(post(public_metrics={"retweet_count": 100}))
        now = datetime(2026, 12, 30, 11, tzinfo=timezone.utc)
        self.assertGreater(score(t, now), score(t, now + timedelta(hours=20)))

    def test_counts(self):
        start = datetime(2026, 12, 28, tzinfo=timezone.utc)
        step = timedelta(hours=1)
        rows = [
            {
                "start": stamp(start + i * step),
                "end": stamp(start + (i + 1) * step),
                "tweet_count": n,
            }
            for i, n in enumerate([0, 0, 3, 6])
        ]
        d = compare(rows, start, start + 4 * step, step)
        self.assertEqual((d["change"], d["change_pct"]), (9, None))
        rows[0]["tweet_count"] = 3
        self.assertEqual(
            compare(rows[::-1], start, start + 4 * step, step)["change_pct"], 200
        )
        self.assertIsNone(compare(rows[1:], start, start + 4 * step, step))
        with self.assertRaises(Failure):
            window("8d")

    def test_trends(self):
        r, c = invoke("trends --country jp", {"data": [{"trend_name": "example"}]})
        self.assertEqual(r["location"]["woeid"], 23424856)
        self.assertEqual(c.spent, 10)


class BudgetAndTransportTests(unittest.TestCase):
    def test_cost(self):
        _, c = invoke(
            "read 123",
            {
                "data": [post()],
                "includes": {
                    "users": [{"id": "u"}],
                    "tweets": [post("2")],
                    "media": [{}],
                },
            },
        )
        self.assertEqual(c.report()["estimated_usd"], 0.025)
        self.assertEqual(usd("0.065"), 65)
        for v in ("-1", "1.0009", "inf", "nan"):
            with self.assertRaises(ValueError):
                usd(v)

    def test_minimum_and_partial(self):
        r, c = invoke("search something --limit 1", {"data": [post(), post("1")]})
        self.assertEqual(c.transport.call_args.args[1]["max_results"], 10)
        self.assertEqual(len(r["posts"]), 1)
        r, c = invoke("discover ai", {"data": [post()]}, budget=50)
        self.assertEqual(c.transport.call_count, 1)
        self.assertIn("Budget", c.warnings[0])
        self.assertEqual(len(r["groups"]), 1)

    def test_no_repeat_after_failure(self):
        r, c = invoke(
            "read 123 --discussion", {"data": [post()]}, Failure("X HTTP 429")
        )
        self.assertEqual(c.transport.call_count, 2)
        self.assertTrue(r["posts"])
        r, c = invoke(
            "read x.com/i/article/1 x.com/i/article/2 3", Failure("X HTTP 403")
        )
        self.assertEqual(c.transport.call_count, 1)
        self.assertEqual(r["posts"], [])

    def test_zero_requests(self):
        for argv in [["search", "a", "--budget", "0"], ["read", "123"]]:
            out = io.StringIO()
            with (
                patch.dict("os.environ", {"X_BEARER_TOKEN": ""}),
                contextlib.redirect_stdout(out),
            ):
                self.assertEqual(main(argv + ["--json"]), 1)
            self.assertEqual(json.loads(out.getvalue())["usage"]["requests"], 0)

    def test_malformed_response_does_not_release_reservation(self):
        client = Client(100, Mock(return_value={"data": None}))
        with self.assertRaises(Failure):
            client.search("topic", 10, "recency", {})
        self.assertEqual(client.spent, 50)
        with self.assertRaises(Failure):
            client.search("another", 10, "recency", {})
        self.assertEqual(client.transport.call_count, 1)

    def test_get_only(self):
        with (
            patch("urllib.request.build_opener") as opener,
            patch.dict("os.environ", {"X_BEARER_TOKEN": "fake-token"}),
        ):
            opener.return_value.open.return_value.__enter__.return_value = io.BytesIO(
                b'{"data":[]}'
            )
            Client().search("hello & ?abc", 10, "recency", {})
            req = opener.return_value.open.call_args.args[0]
            self.assertEqual(req.get_method(), "GET")
            self.assertTrue(
                req.full_url.startswith("https://api.x.com/2/tweets/search/recent?")
            )
            self.assertNotIn("fake-token", req.full_url)
            self.assertIn("%26", req.full_url)
            self.assertIsNone(NoRedirect().redirect_request(req))


if __name__ == "__main__":
    unittest.main()
