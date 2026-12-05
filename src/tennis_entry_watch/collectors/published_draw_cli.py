import argparse
import os
from datetime import date
from pathlib import Path

from tennis_entry_watch.collectors.live_tennis_snapshot import load_live_snapshot
from tennis_entry_watch.collectors.published_draws import collect_configured_draws
from tennis_entry_watch.collectors.tournament_catalog import load_catalog


def write_collection_summary(updated: int, warnings: list[str]) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = ["## Published draw collection", "", f"Updated snapshots: {updated}."]
    if warnings:
        lines.extend([
            "", "Some sources could not be refreshed. Existing valid snapshots were retained where available.", "",
            *(f"- {warning.splitlines()[0]}" for warning in warnings),
        ])
    else:
        lines.extend(["", "All attempted draw sources completed without warnings."])
    with Path(summary_path).open("a", encoding="utf-8") as summary:
        summary.write("\n".join(lines) + "\n\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill published tournament draws")
    parser.add_argument("--config", type=Path, default=Path("data/tournaments/draw_sources.json"))
    parser.add_argument("--catalog", type=Path, default=Path("data/tournaments/catalog.json"))
    parser.add_argument("--ranking", type=Path, default=Path("data/rankings/atp-live-current.json"))
    parser.add_argument("--output", type=Path, default=Path("data/entry-snapshots"))
    parser.add_argument("--as-of", type=date.fromisoformat)
    args = parser.parse_args()
    updated, warnings = collect_configured_draws(
        args.config,
        load_catalog(args.catalog),
        load_live_snapshot(args.ranking),
        args.output,
        as_of=args.as_of,
    )
    print(f"published draws: {updated} updated")
    for warning in warnings:
        print(f"warning: {warning}")
    write_collection_summary(updated, warnings)


if __name__ == "__main__":
    main()
