# Retrieval guide

## Query and cost choices

| Operation | Resources requested | Estimated USD before daily deduplication |
| --- | --- | --- |
| read | Post, author, direct references, media | 0.015 for a post and user, up to 0.065 reserved per input ID |
| read --thread | Also one recent author search | Up to 0.050 extra by default |
| read --discussion | Author search, replies and quotes | Up to 0.150 extra by default |
| search | 10–100 posts, no expansions | 0.005 per returned post |
| discover ai | Four searches, up to 10 posts each | Up to 0.200 |
| discover TOPIC | Relevancy and recency, up to 10 each | Up to 0.100 |
| counts | One recent count query | 0.005 |
| trends | One region | 0.010 |

`read` handles `x.com`, `twitter.com`, `/i/status/`, photo or video suffixes,
share parameters and numeric IDs. A standalone Article link adds up to 0.050
for a recent URL search. The link must match the publishing post's own URL
entities. Links inside the Article body are excluded. If the extra lookup
cannot run, the CLI keeps the matched search text and flags missing expansions.
Lookup can read older posts by ID. Article text uses `article.plain_text`, with missing code blocks
listed separately. Embedded media keys may lack URLs. Long posts use
`note_tweet.text`. Links come from entities, including those outside the
short text. Media objects expose available images, video previews, duration
in milliseconds and MP4 bitrates. Nothing is downloaded. The CLI never opens
a supplied URL.

Thread results include author posts connected to the selected post by reply
edges. Check `thread_graph` for forks and missing parents. Other posts from
the same author in that conversation appear in `other_author_posts`. A gap
can split a genuine thread, especially at the seven-day boundary.

A lookup reserves three posts, three users and four media objects per ID.
The reservation adjusts to observed resources after each response. This is
a conservative estimate under the published pricing model. Failed network
attempts retain their reservation. Check the Developer Console for billing.
No balance endpoint is called by the skill. Keep the limit high enough for
the reservation, even if the likely debit is lower. No automatic retries.

## Finding useful candidates

Recent queries use a rolling window (`--since 6h`, `24h`, `3d`, `7d`) in UTC,
with a small margin for indexing and clock drift. Use parentheses around OR
groups. Keep the final query within 512 characters including filters.

```bash
python3 scripts/x_search.py search '("video generation" OR 视频生成) has:videos -is:retweet' --since 3d
python3 scripts/x_search.py search 'from:OpenAI has:links' --sort recency --limit 10
python3 scripts/x_search.py search 'conversation_id:1234567890 is:reply' --since 7d
python3 scripts/x_search.py discover opensource --mode quick
python3 scripts/x_search.py counts '"AI agent" -is:retweet' --since 12h --interval hour
python3 scripts/x_search.py trends --woeid 1
```

- `search` accepts X syntax unchanged unless you add `--lang` or
  `--has-video`. A display limit below 10 still requests 10. Markdown shows
  excerpts, JSON keeps the full returned text. Without expanded users, follow
  `https://x.com/i/status/ID` or pass IDs to `read` to get handles.
- `discover` excludes replies and pure reposts. `ai` samples a maintained
  publisher list plus open release, agent and multimodal queries. Presets
  include `models`, `agents`, `coding`, `video`, `image`, `opensource`, `research`
  and `products`. Any other string is a custom query. `quick` requests 10
  candidates once. `deep` requests up to 100 total and can use the entire
  default budget. Query details are in JSON under `searches`.
- The score discounts older posts and uses log-scaled interactions. Reposts
  weigh 3, quotes and bookmarks 2, likes 1 and replies 0.25. Missing metrics
  contribute no points. The shortlist preserves query diversity when space
  allows. Groups retain related posts. These heuristics cannot establish truth,
  authorship or a platform-wide ranking.
- `counts` defaults to two 24-hour periods ending at the last completed UTC
  hour. For other durations it compares the two most recent equal sets of
  complete buckets, omitting a spare leading bucket. Missing buckets suppress
  the comparison. Match counts can include the same author many times.
- `trends` defaults to worldwide. Use `--country US`, `JP`, `GB` or a supported
  WOEID. Missing tweet counts are unknown.

## Official references

[Pricing](https://docs.x.com/x-api/getting-started/pricing) ·
[Post fields](https://docs.x.com/x-api/fundamentals/data-dictionary) ·
[Search](https://docs.x.com/x-api/posts/search-recent-posts) ·
[Operators](https://docs.x.com/x-api/posts/search/integrate/build-a-query) ·
[Counts](https://docs.x.com/x-api/posts/counts/introduction) ·
[Trends](https://docs.x.com/x-api/trends/get-trends-by-woeid)

## Observations from one live check

A small comparison on 2026-12-30 found course promotions in a broad AI
query. Topic queries returned more relevant demos but missed a high-engagement
release found by querying publishers directly. A four-query run returned
36 unique posts. Three top candidates covered the same version from the
same account. Grouping those together retains the linked benchmarks as
supporting posts. This sample explains the defaults and does not establish
a recall guarantee. Sampling and X search rankings vary over time.

A status lookup returned a long note, a quoted Article, MP4 variants and
outbound GitHub links. A separate Article URL resolved through its publishing
post. A conversation sample returned five author posts, ten other replies
and eight quotes. Availability depends on the post and time window.
