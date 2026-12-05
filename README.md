# Tennis Entry Watch

Tennis Entry Watch is a small, auditable tracker for upcoming ATP men's singles entry lists. Its focus is direct acceptances, alternates, withdrawals, protected rankings, wild cards, projected seeds, provenance, and list history—not live scores or full ranking calculations.

## Current status

The current milestone turns the proof of concept into a multi-tournament, installable entry watch. It includes the official Winston-Salem announcement and the official US Open men's main-draw/alternate PDF, an objective alternate queue, qualifying-list support, live rankings, ranking-ordered player schedules, validated domain models, structured change detection, a standards-based PWA, and GitHub Pages automation.

The moving tournament catalog now generates pages for the current week and the next five weeks. Grand Slams and ATP Tour events appear first, followed by every Challenger event in scope. A calendar event is shown as `MONITORING` until a tracked entry list appears; finished events leave the homepage and remain in the archive. Pages with schedule data include listed main-draw and qualifying players, current ranks, projected seeds, qualifying-alternate overflow, and unassigned reserved places.

When an official draw is published, the event changes to `DRAW PUBLISHED`, all pre-draw entry and alternate projections close, placeholder places disappear, and the page links to the official draw. The event remains visible while it is in progress and moves to the archive after its end date.

## Architecture

```text
validated JSON snapshots
        ↓
Pydantic domain models
        ↓
deterministic comparison
        ↓
structured changes + static HTML
```

The repository's JSON and Git history provide an audit trail, while `EntryChange` supplies explicit domain history. Every entry carries its source URL, retrieval time, source type, and collector name.

Important boundaries:

- An `OUT` entry is an explicit withdrawal and records its previous status.
- A player missing from the new snapshot produces `PLAYER_REMOVED`; the detector does not guess that this means withdrawal.
- `ALT` entries require unique positive alternate positions.
- Statuses are an enum that can be extended when a verified ATP-specific case appears.
- Unknown facts remain `null`; sample values are clearly marked fictional.

## Repository layout

```text
src/tennis_entry_watch/
  models/          Pydantic domain types
  changes/         Snapshot comparison
  site/            Static HTML generation
data/entries/      Git-tracked snapshots
data/tournaments/  Moving calendar catalog and reviewed overrides
assets/pwa/         Source app icons copied by the site build
docs/sources/       Per-source access and provenance reviews
tests/             Offline unit tests
site/              Generated GitHub Pages artifact
.github/workflows/ CI and Pages deployment
```

## Development

Python 3.11 or newer is required.

```bash
python -m venv .venv
# Activate the environment, then:
python -m pip install -e ".[dev]"
pytest
python -m tennis_entry_watch.site.build
# Explicit network operations:
python -m tennis_entry_watch.collectors.live_tennis_cli
python -m tennis_entry_watch.collectors.tournament_catalog_cli
python -m tennis_entry_watch.collectors.winston_salem_cli
```

The build combines verified `data/entries/*/current.json` files with the moving catalog and schedule snapshot. It writes the six-week dashboard, one page per tracked tournament, player schedules, the archive, installation instructions, the web app manifest, and a versioned service worker. Tests are fully offline and never contact third-party sites. Collectors write only after HTTP, parsing, count, and Pydantic validation succeed, using an atomic file replacement.

## Progressive Web App

The deployed GitHub Pages site is installable on supported Android browsers and as an iPhone/iPad Home Screen web app. Every generated page links the root-scoped manifest and service worker, so tournament pages opened directly still belong to the same app.

- Online navigations use the network first, ensuring entry-list updates are not hidden by stale cache data.
- A successful build precaches the current tracked tournament snapshot for offline fallback.
- The cache name includes a content hash; a changed build activates a new cache and removes the old version.
- Only same-origin generated assets are cached. External source pages are never intercepted.
- `site/install/index.html` provides Android and iOS installation instructions and uses the browser install prompt when available.

Push notifications and synced favourites need a subscription store and push-sending service; they are deliberately outside this static PWA milestone.

## Change detection

`detect_changes(previous, current)` currently reports:

- `PLAYER_ADDED`
- `PLAYER_REMOVED`
- `PLAYER_WITHDRAWN`
- `ALT_POSITION_CHANGED`
- `ALT_TO_MAIN_DRAW`
- `STATUS_CHANGED`
- `ENTRY_RANK_CHANGED`

It rejects snapshots for different tournaments and snapshots supplied out of chronological order. Inputs are validated before comparison.

## Automation

`test.yml` runs tests and verifies the static build on pushes and pull requests. `deploy-pages.yml` tests, builds, uploads the `site/` artifact, and deploys it through GitHub Pages on pushes to `main`, manual dispatch, or successful completion of the data-refresh workflow.

`refresh-data.yml` runs three times per day and on manual dispatch. It runs the offline suite, retrieves the Live Tennis ranking and schedule pages, refreshes the annual Grand Slam/ATP/Challenger catalog, retains entry history, and collects published draws. After data-quality validation and rebuilding the site, changed data are committed directly to `main` and the successful run triggers deployment. No manual merge is required. Ranking/schedule retrieval timestamps alone do not create a data change; the workflow run records the time of the successful check.

The calendar source is checked into `data/tournaments/catalog.json`, while reviewed name/date corrections live in `data/tournaments/overrides.json`. At a year boundary, the new year's events are merged with prior catalog history so archived pages are retained.

The refresh workflow requires `contents: write` to publish validated data. It uses the temporary repository-scoped `GITHUB_TOKEN`; no personal token or source credential is stored. Draw-source warnings appear in the Actions run summary as well as the logs, so a successful run is not mistaken for a guarantee that every external source was available.

The repository owner must select **GitHub Actions** as the Pages source in repository settings. Deployment uses GitHub's standard Pages permissions and requires no secrets. The workflow is prepared but cannot deploy until the repository exists on GitHub and Pages is enabled.

## Provenance policy

Important external facts must retain source URL, retrieval timestamp, source type, and collector. Preferred sources are ATP official material, official tournament material, then established specialist sources. Lower-confidence material must not silently replace higher-confidence facts. AI-extracted material, if introduced later, remains explicitly labeled and must pass deterministic validation before publication.

## Wild cards and qualifying queues

Official ATP/Challenger PDFs provide entry methods, including seeded `WC1`/`WC 1`, protected rankings and junior entries (`JR`/`JE`). An `Alt` in a published draw means that player **entered** from the alternate list; it is not a player still waiting. Qualifying arrivals retain this distinction in their history.

Before publication, explicit singles wild-card lists on the exact event's Wikipedia page are collected as secondary evidence when available. Reviewed official news announcements can be configured under `wildcard_announcements` in `data/tournaments/draw_sources.json`, with separate `main_wildcards` and `qualifying_wildcards`. Generic participation news is not enough to classify a player as WC. Confirmed entry methods survive less-detailed schedule refreshes; the published draw takes priority.

Qualifying projections reserve WC places according to ATP draw composition (for example, 20 direct places plus 4 WCs in a 24-player Challenger qualifying draw). Excess tracked candidates form a ranked `PROJ Q ALT` queue. The final known queue is retained after draw publication. A draw alone cannot reconstruct players who signed in but never entered, so missing qualifying-alternate data remains explicitly unavailable rather than being generated from ranking alone.

Main-draw and qualifying queues retain positions from a single snapshot rather than combining queues from different dates. Verified main-draw queues take priority over projections. Unnamed `Qualifier` places in provisional PDFs are not player entries. Every snapshot is revalidated before writing, so an invalid collection cannot overwrite the last valid snapshot or its pre-draw history.

## First real source

The Winston-Salem collector parses a dated official tournament announcement containing 37 explicitly identified direct entries and their 2026-07-27 rankings. The US Open snapshot contains 104 current main-field names, 99 alternates, one withdrawal, and one promotion from the official report created on 2026-08-02. Neither dataset infers entry from ranking alone.

## Known limitations

- The comparison demo remains fictional; the Winston-Salem snapshot is real sourced data.
- Live Tennis is a tracked secondary source and can change its HTML structure; parser or validation failures retain the last valid snapshot.
- The ATP calendar pages are protected against unattended scraping, so the automated catalog parser uses structured annual Wikipedia calendars as a secondary source and retains ATP official calendar URLs for human verification. The last valid catalog remains in place if collection or validation fails.
- Name-derived player IDs are a conservative fallback because this announcement exposes no stable ATP identifier; there is no fuzzy matching.
- Validation covers table size, ranking order, normalized uniqueness, ranking/schedule overlap, and previous-snapshot overlap; it cannot verify facts that the source does not publish.
- Until a verified qualifying list is available, registered main-draw alternates are shown as projected qualifying candidates (`PROJ Q`).
- Queue distance is deterministic; it is not presented as a subjective probability.
- The archive preserves tournament pages, but it does not yet render a chronological per-player change timeline.
- Projected seeds are accepted as sourced data; no seeding calculation is implemented.

## Recommended next milestone

Add official-source collectors for qualifying and alternate lists without allowing secondary data to overwrite verified statuses, then render the structured withdrawal/promotion history as a timeline.
