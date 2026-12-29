# Screen Atlas

A bilingual discovery app for **41,840 films and TV shows**. Browse 737 collections, build private lists, and adjust how closely recommendations follow a favorite title.

Start with *Inception*, keep the theme of dreams, and let the format change. *Paprika* is a natural next pick. Screen Atlas lets you pin the part of a story you care about, then shows what connects each recommendation to your starting point.

[Run locally](#run-locally) · [Explore the ranking methods](#how-recommendations-work) · [Evaluation data](data/benchmark.json) · [Deployment guide](docs/deploy.md)

![Daily picks and personalized genre channels in Screen Atlas](docs/discover.png)

## Run locally

Double-click [start.cmd](start.cmd) on Windows or run the following command with Python 3.10+. The application server uses the Python standard library.

```bash
python server.py
```

Open [localhost on port 8766](http://127.0.0.1:8766/). If the port is busy, use the address printed in the terminal. To choose a port and skip automatic browser launch, run `python server.py --port 8877 --no-browser`.

The local version supports guest libraries and separate user accounts. See [accounts and email verification](docs/accounts.md) for administrator setup and [deployment](docs/deploy.md) for public hosting requirements.

## Finding something to watch

- **Daily discovery.** Six daily picks and three genre channels draw from 21,082 live-action films, 11,677 live-action shows, 4,385 animated films, and 4,696 animated shows.
- **Search and filters.** Search in English or Chinese, exclude several genres at once, or set a tolerance for horror. Intensity estimates use metadata and plot keywords, so individual scenes can slip through.
- **Series navigation.** Expand a collection in release order. Filters apply inside the collection, and sequels share a slot before pagination. Some remakes and spin-offs still need manual review.
- **Title pages.** Hover over a poster for a synopsis. Open it for the full available plot, cast, crew, and viewing links. Direct title pages, regional availability lookups, and platform searches are labeled separately.
- **Personal libraries.** A film can belong to several private lists. Each account can leave one editable rating and review per title. Moderators can hide or restore reviews.

| Title details and viewing options | A collection in release order |
| --- | --- |
| ![Title page](docs/title.png) | ![Series view](docs/series.png) |

## Languages and posters

Search for **哪吒之魔童闹海** in English mode and the result reads **Ne Zha 2**. Switching languages keeps the search, filters and watchlist intact. Machine-translated titles, AI suggestions, alternate titles, romanizations and provisional names have separate labels. A translated plot excerpt can be opened alongside the full original synopsis.

Posters load from local files first. When a provider fails, the browser tries other available images for the same work. A still is labeled as such. If all sources fail, a title card keeps the film identifiable. On unreliable connections, choose **Filters → Local posters only** to browse titles with bundled or installed artwork.

## How recommendations work

An early version matched overlapping tags. *Breaking Bad* could match almost anything labeled “family” and “illness.” The word *dream* was another trap. Entering someone else's dream and dreaming of becoming a singer make for very different stories.

The retrieval pipeline separates specific themes from broad genres, downweights common clues, and handles ambiguous expressions. A shared filter stage feeds two recommendation columns. One keeps the original format and medium. The other changes at least one of them.

![Pinned themes and the exploration slider on a title page](docs/explore.png)

| Ranker | How it selects titles |
| --- | --- |
| Weighted tags | Compare genres, keywords, themes, and creative credits. |
| TF-IDF | Expand title and synopsis terms with frequent co-occurrences, then accumulate cosine similarity through an inverted index. |
| TF-IDF + MMR | Penalize candidates that closely resemble an already selected title using maximal marginal relevance. |
| Theme exploration | Combine themes, genres, text, and vote-smoothed ratings before reranking for variety. |

The last two rankers rerank up to 120 candidates per column. Moving the slider toward exploration increases the penalty for repetition. Adjacent settings can produce the same list.

**Two-title search** requires positive similarity to both starting titles and ranks candidates by the harmonic mean of the two scores. A close match to one film can only compensate so much for a weak connection to the other. The first title determines the two columns.

## Personalization and community signals

Watching a film with friends says less about personal taste than explicitly liking it. The profile gives a watched title +0.5, a watchlist entry +2, and an interest mark +3. A dislike overrides other marks on the title with −4. These signals influence daily picks more strongly than title-to-title recommendations.

New accounts start with a daily rotation. As feedback accumulates, the app smooths public ratings by vote count. A pair of titles gains a community preference signal only when at least three opted-in accounts favor both. Repeated actions are consolidated. Review text is excluded from sentiment scoring.

Session cookies keep users signed in. Browsing history is off by default. When enabled, repeat visits to the same title count once per 30 minutes. Withdrawing permission clears that history. While the service is running, an hourly job clears expired data and refreshes statistics. Library and review changes trigger earlier updates. Administrators can inspect the latest refresh and past experiments.

## Does a more varied list lead to more discoveries?

In a [blind study of an earlier version](data/study.json), 20 participants rated five-title lists from three rankers in both columns, yielding 120 evaluations. The cross-format results below average 20 responses per method.

| Historical ranker | Relevance / 5 | Diversity / 5 | New discoveries per list |
| --- | ---: | ---: | ---: |
| Tags | 2.60 | 3.15 | **1.55** |
| Text vectors | 2.20 | 3.25 | 1.45 |
| Vectors + diversity reranking | 2.15 | **3.35** | 0.90 |

The lists rated most diverse produced the fewest reported discoveries. That finding motivated a user-controlled slider. The study covered four starting titles. Theme exploration and two-title search were added later and have yet to undergo a new blind test.

<details>
<summary>Current offline benchmark · 40 starting titles and four rankers</summary>

Ten starting titles per catalog category were sampled with seed 486. Each method generated 80 five-title lists with a rating floor of 6.0, exploration set to 0.5, and personalization disabled.

| Cross-format results | Unique titles in 200 slots | Mean intra-list distance |
| --- | ---: | ---: |
| Tags | 198 | 0.8584 |
| TF-IDF | 191 | 0.7846 |
| TF-IDF + MMR | 191 | 0.8381 |
| Theme exploration | 182 | 0.8130 |

Intra-list distance averages pairwise distances within each list, then averages across starting titles. The measure uses one minus redundancy, combining text cosine similarity with Jaccard similarity over genres, keywords, and themes. MMR uses the same features during ranking, giving it a direct advantage on this metric. [Benchmark records](data/benchmark.json) include the starting titles.

```bash
python -m unittest -v
python benchmark.py --out comparison.json
```

</details>

## System layout

| Components | Responsibility |
| --- | --- |
| [features.py](features.py) · [themes.py](themes.py) | Normalize text, extract themes, and build the compressed retrieval index. |
| [engine.py](engine.py) | Search bilingual titles, score candidates, rerank, and explain matches. |
| [library.py](library.py) · [discovery.py](discovery.py) | Apply filters, group collections, and generate daily and theme-guided picks. |
| [signals.py](signals.py) · [metadata.py](metadata.py) | Refresh community statistics and load detailed metadata and viewing links on demand. |
| [accounts.py](accounts.py) · [community.py](community.py) | Manage sessions, verification, lists, reviews, and moderation. |
| [server.py](server.py) · [web](web/) | Serve the WSGI API and responsive bilingual interface. |
| [benchmark.py](benchmark.py) · [Ranking tests](test_atlas.py) · [Library tests](test_library.py) | Measure diversity and check recommendation constraints and API behavior. |

## Catalog sources

The original [Netflix snapshot](https://www.kaggle.com/datasets/victorsoeiro/netflix-tv-shows-and-movies) was expanded with TMDB [films](https://www.kaggle.com/datasets/asaniczka/tmdb-movies-dataset-2023-930k-movies) and [series](https://www.kaggle.com/datasets/asaniczka/full-tmdb-tv-shows-dataset-2023-150k-shows), [Cinemeta](https://v3-cinemeta.strem.io/manifest.json), [collection metadata](https://www.kaggle.com/datasets/rounakbanik/the-movies-dataset), [Douban aliases](https://www.kaggle.com/datasets/william18652/douban-movies), [Bangumi](https://github.com/bangumi-data/bangumi-data), and [TVmaze](https://www.tvmaze.com/api). Snapshot ratings prefer IMDb, then TMDB or Douban. Title pages identify the source.

The language and artwork supplement uses [Wikidata identifiers and labels](https://www.wikidata.org/wiki/Property:P4529), the catalog sources above and offline [Argos Translate](https://github.com/argosopentech/argos-translate) output. The app does not send searches or viewing histories to a translation service. Matching by title and year is imperfect. The catalog still has gaps, especially for regional releases.

The repository includes a compressed index and 300 poster thumbnails. Other posters load online as needed. Images and plot material belong to their respective rights holders. User accounts, raw surveys, and full source datasets are excluded. The original study catalog was only partially preserved. See [catalog coverage and local media](docs/data.md) for details.
