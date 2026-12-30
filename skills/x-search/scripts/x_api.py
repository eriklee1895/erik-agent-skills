"""Read-only X v2 transport. Prices in integer thousandths of a US dollar."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

FIELDS = "created_at,author_id,conversation_id,lang,public_metrics,note_tweet,article,entities,attachments,referenced_tweets"
EXPANSIONS = "author_id,referenced_tweets.id,referenced_tweets.id.author_id,attachments.media_keys"
MEDIA = "duration_ms,height,width,preview_image_url,url,alt_text,variants"


class Failure(Exception):
    """Safe to show to the user."""


def usd(value):
    try:
        amount = Decimal(value)
        if (
            amount.is_finite()
            and 0 <= amount <= 1000
            and amount * 1000 == int(amount * 1000)
        ):
            return int(amount * 1000)
    except (InvalidOperation, ValueError):
        pass
    raise ValueError("Expected USD with at most 3 decimals, e.g. 0.25")


def stamp(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def duration(s):
    m = re.fullmatch(r"([1-9][0-9]{0,4})([mhd])", s)
    if m:
        span = timedelta(minutes=int(m[1]) * {"m": 1, "h": 60, "d": 1440}[m[2]])
        if span <= timedelta(days=7):
            return span
    raise Failure("Use a recent duration such as 30m, 24h, 3d or 7d (maximum).")


def window(s):
    end = now() - timedelta(seconds=30)
    return {
        "start_time": stamp(
            max(end - duration(s), now() - timedelta(days=7) + timedelta(seconds=60))
        ),
        "end_time": stamp(end),
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def bearer():
    token = os.getenv("X_BEARER_TOKEN", "").strip()
    if not token or not token.isascii() or any(c.isspace() for c in token):
        raise Failure("Export a valid X_BEARER_TOKEN in the invoking environment.")
    return token


def fetch(path, params):
    token = bearer()
    url = "https://api.x.com/2/" + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "x-search/1.0"})
    req.add_unredirected_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as response:
            data = json.load(response)
    except urllib.error.HTTPError as e:
        hint = {
            401: "check X_BEARER_TOKEN",
            402: "check X credits",
            403: "check endpoint access",
            404: "resource unavailable",
            429: "rate limited; retry later",
        }.get(e.code, "check the query or endpoint")
        if e.code == 429 and e.headers.get("x-rate-limit-reset", "").isdigit():
            hint += " after Unix time " + e.headers["x-rate-limit-reset"]
        if e.code == 400:
            try:
                error = json.loads(e.read(4096))
                hint = str(error.get("errors") or error.get("detail") or hint).replace(
                    token, "[hidden]"
                )[:400]
            except (ValueError, AttributeError, OSError):
                pass
        raise Failure(f"X HTTP {e.code} ({hint})") from None
    except (OSError, ValueError, http.client.HTTPException):
        raise Failure(
            "X request failed (network, timeout or invalid JSON). No automatic retry."
        ) from None
    if not isinstance(data, dict):
        raise Failure("Unexpected X response.")
    return data


class Client:
    def __init__(self, budget=500, transport=fetch):
        self.budget = budget
        self.transport = transport
        self.spent = 0
        self.log = []
        self.warnings = []
        self.stopped = None

    def get(self, path, params, maximum):
        if self.stopped:
            raise Failure(self.stopped)
        if self.spent + maximum > self.budget:
            raise Failure(
                f"Budget limit. This request reserves up to ${maximum / 1000:.3f}, remaining ${(self.budget - self.spent) / 1000:.3f}. Reduce the batch or change --budget."
            )
        if self.transport is fetch:
            bearer()
        item = {"endpoint": path, "reserved_usd": maximum / 1000}
        self.log.append(item)
        self.spent += maximum
        try:
            d = self.transport(path, params)
            # Empty search results may omit data. Reject malformed envelopes
            # before releasing a reservation or issuing another paid request.
            if (
                not isinstance(d, dict)
                or not isinstance(d.get("data", []), list)
                or not isinstance(d.get("includes", {}), dict)
            ):
                raise Failure("Unexpected X response structure.")
        except Failure as exc:
            item["outcome"] = "failed"
            self.stopped = str(exc)
            raise
        count = len(d.get("data") or [])
        inc = d.get("includes", {})
        sizes = {k: len(inc.get(k, [])) for k in ("tweets", "users", "media")}
        cost = (
            maximum
            if path.startswith(("tweets/counts/", "trends/"))
            else 5 * (count + sizes["tweets"] + sizes["media"] + 2 * sizes["users"])
        )
        self.spent += cost - maximum
        item.update(returned=count, includes=sizes, estimated_usd=cost / 1000)
        if cost > maximum:
            self.warnings.append(
                "Returned resources exceeded the estimated reservation."
            )
        if d.get("errors"):
            self.warnings.extend(
                f"{e.get('resource_id', 'resource')}: {e.get('title', 'unavailable')}"
                for e in d["errors"]
            )
        return d

    def report(self):
        return {
            "requests": len(self.log),
            "estimated_usd": self.spent / 1000,
            "budget_usd": self.budget / 1000,
            "calls": self.log,
        }

    def search(self, query, limit, sort, dates):
        if not query.strip() or len(query) > 512:
            raise Failure("Recent query must contain 1–512 characters.")
        n = max(10, limit)
        return self.get(
            "tweets/search/recent",
            {
                "query": query,
                "max_results": n,
                "sort_order": sort,
                "tweet.fields": FIELDS,
                **dates,
            },
            5 * n,
        )

    def lookup(self, ids):
        # Reserve one Post, up to two referenced Posts, their authors and four media per input.
        return self.get(
            "tweets",
            {
                "ids": ",".join(ids),
                "tweet.fields": FIELDS,
                "expansions": EXPANSIONS,
                "media.fields": MEDIA,
                "user.fields": "name,username",
            },
            65 * len(ids),
        )
