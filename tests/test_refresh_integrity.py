import pytest
from pydantic import ValidationError

from tennis_entry_watch.collectors.entry_snapshots import (
    load_entry_snapshots,
    merge_published_draw_history,
    predraw_snapshot_path,
    snapshot_path,
    write_entry_snapshot,
)
from tennis_entry_watch.collectors.live_tennis_snapshot import entry_lists_from_live_snapshot
from tennis_entry_watch.collectors.published_draws import _atp_text_names
from tennis_entry_watch.collectors.published_draw_cli import write_collection_summary
from tennis_entry_watch.models import EntryList, EntryStatus, SourceType


@pytest.fixture
def tracked(synthetic_catalog, synthetic_live_snapshot):
    return entry_lists_from_live_snapshot(
        synthetic_live_snapshot, synthetic_catalog, synthetic_catalog.tracking_started_at,
    )[0]


@pytest.mark.parametrize("verified", [False, True])
def test_main_queue_does_not_mix_alternate_positions_from_different_dates(tracked, verified):
    if verified:
        tracked.entries = [item.model_copy(update={
            "source": item.source.model_copy(update={"collector": "fixture_entry_list"}),
        }) for item in tracked.entries]
    main = [item for item in tracked.entries if item.status == EntryStatus.DA]
    old_queue = [item for item in tracked.entries if item.status == EntryStatus.ALT]
    current_queue = [item.model_copy(update={"alternate_position": i}) for i, item in enumerate(old_queue[2:], 1)]
    published = tracked.model_copy(update={"entries": [*main, *current_queue]})

    merged = merge_published_draw_history(published, tracked)

    EntryList.model_validate(merged.model_dump())
    assert [item for item in merged.entries if item.status == EntryStatus.ALT] == current_queue
    assert merge_published_draw_history(merged, tracked).entries == merged.entries


def test_verified_history_replaces_the_entire_projected_queue(tracked):
    main = [item for item in tracked.entries if item.status == EntryStatus.DA]
    queue = [item for item in tracked.entries if item.status == EntryStatus.ALT]
    verified_queue = [item.model_copy(update={
        "source": item.source.model_copy(update={"collector": "official_entry_report", "source_type": SourceType.ATP_OFFICIAL}),
    }) for item in queue[2:]]
    history = tracked.model_copy(update={"entries": [*main, *verified_queue]})

    merged = merge_published_draw_history(tracked, history)

    EntryList.model_validate(merged.model_dump())
    assert [item for item in merged.entries if item.status == EntryStatus.ALT] == verified_queue


def test_history_queue_does_not_restore_a_player_already_in_the_field(tracked):
    main = [item for item in tracked.entries if item.status == EntryStatus.DA]
    queue = [item for item in tracked.entries if item.status == EntryStatus.ALT]
    wildcard = queue[0].model_copy(update={"status": EntryStatus.WC, "alternate_position": None})
    protected = main[0].model_copy(update={"status": EntryStatus.PR, "entry_rank": 80})
    history = tracked.model_copy(update={"entries": [protected, *main[1:], *queue]})
    published = tracked.model_copy(update={"entries": [*main, wildcard]})

    merged = merge_published_draw_history(published, history)

    EntryList.model_validate(merged.model_dump())
    assert next(item for item in merged.entries if item.player.player_id == protected.player.player_id).status == EntryStatus.PR
    result_wc = next(item for item in merged.entries if item.player.player_id == wildcard.player.player_id)
    assert result_wc.status == EntryStatus.WC
    assert result_wc.previous_status is None
    assert [item.alternate_position for item in merged.entries if item.status == EntryStatus.ALT] == [2, 3, 4, 5, 6]


@pytest.mark.parametrize("invalid_kind", ["positions", "players", "status_fields"])
def test_invalid_updates_cannot_overwrite_current_or_predraw_files(tmp_path, tracked, invalid_kind):
    write_entry_snapshot(tracked, tmp_path)
    current = snapshot_path(tmp_path, tracked.tournament.tournament_id)
    predraw = predraw_snapshot_path(tmp_path, tracked.tournament.tournament_id)
    before = {path: path.read_bytes() for path in [current, predraw]}
    entries = list(tracked.entries)
    if invalid_kind == "positions":
        entries[-1] = entries[-1].model_copy(update={"alternate_position": 1})
    elif invalid_kind == "players":
        entries.append(entries[0])
    else:
        entries[-1] = entries[-1].model_copy(update={"status": EntryStatus.WC})
    invalid = tracked.model_copy(update={"entries": entries})

    with pytest.raises(ValidationError):
        write_entry_snapshot(invalid, tmp_path)

    assert {path: path.read_bytes() for path in before} == before
    assert not list(tmp_path.rglob("*.tmp"))


def test_invalid_snapshot_error_identifies_the_tournament_path(tmp_path):
    path = snapshot_path(tmp_path, "broken-event-2026")
    path.parent.mkdir()
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="broken-event-2026"):
        load_entry_snapshots(tmp_path)


@pytest.mark.parametrize("placeholder", [
    "Q Qualifier", "Qualifier", "QUALIFIER", "Q QUALIFIER", "QUALIFIER 2", "Qualifier / Lucky Loser",
    "Q Qualifier/LL", "Lucky Loser", "TBA", "TBD", "TO BE ANNOUNCED", "Q1", "Bye",
])
def test_unfilled_places_in_provisional_draws_are_not_players(placeholder):
    rows = _atp_text_names(
        f"Main Draw Singles\n1 WC1 GIRON, Marcos USA\n2 {placeholder}\n3 {placeholder}\nRound of 32",
        "Main Draw Singles",
    )
    assert len(rows) == 1
    assert rows[0][:2] == ("Marcos GIRON", EntryStatus.WC)


def test_exact_repeated_pdf_rows_are_only_parsed_once():
    rows = _atp_text_names(
        "Main Draw Singles\n1 PR SAMPLE, Player USA\n1 PR SAMPLE, Player USA\n2 Q NAMED, Qualifier GBR\nRound of 32",
        "Main Draw Singles",
    )
    assert len(rows) == 2
    assert rows[0][1] == EntryStatus.PR
    assert rows[1][0] == "Qualifier NAMED"


def test_conflicting_draw_positions_are_rejected_not_silently_deduplicated():
    with pytest.raises(ValueError, match="draw position 1"):
        _atp_text_names("Main Draw Singles\n1 SAMPLE, Player USA\n1 ANOTHER, Player GBR", "Main Draw Singles")


@pytest.mark.parametrize("warnings", [[], ["fixture-open-2026: invalid snapshot\nprivate validation details", "source: HTTP 429"]])
def test_actions_summary_makes_partial_refreshes_visible(tmp_path, monkeypatch, warnings):
    path = tmp_path / "summary.md"
    path.write_text("Earlier step\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    write_collection_summary(3, warnings)
    content = path.read_text(encoding="utf-8")
    assert content.startswith("Earlier step\n")
    assert "Updated snapshots: 3" in content
    if warnings:
        assert "Some sources could not be refreshed" in content
        assert "fixture-open-2026: invalid snapshot" in content
        assert "source: HTTP 429" in content
        assert "private validation details" not in content
    else:
        assert "completed without warnings" in content


def test_summary_is_optional_outside_actions(monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    write_collection_summary(0, ["source unavailable"])
