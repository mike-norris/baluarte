"""How labels classify a work item (M29.1, ADR-0032), and reading epic labels from GitLab."""

from typing import Any

import pytest

from baluarte.finance.classification import ClassificationRefused
from baluarte.finance.labels import EntryIn, entries_of
from baluarte.finance.work_items import UNREAD, Resolved, match, resolve
from baluarte.integrations.gitlab import epics, merge_requests
from baluarte.integrations.gitlab.client import UnsupportedField

MAP = entries_of(
    [
        EntryIn("Build", "capex"),
        EntryIn("Run", "opex"),
        EntryIn("Shared", "mixed", 40),
        EntryIn("Shared-60", "mixed", 60),
        EntryIn("Also build", "capex"),
    ]
)


def test_matching_ignores_case_and_unmapped_labels() -> None:
    assert match(MAP, ["build", "team a"]).treatment == "capex"
    assert match(MAP, ["Build", "Also build"]).kind == "mapped"
    assert match(MAP, ["team a"]).kind == "none"
    assert match(MAP, []).kind == "none"


def test_labels_mapping_to_different_treatments_conflict() -> None:
    assert match(MAP, ["Build", "Run"]) == match(MAP, ["run", "BUILD"])
    assert match(MAP, ["Build", "Run"]).kind == "conflict"
    assert match(MAP, ["Build", "Run"]).labels == ("Build", "Run")
    # Two different mixed shares conflict too.
    assert match(MAP, ["Shared", "Shared-60"]).kind == "conflict"


@pytest.mark.parametrize(
    ("item", "epic", "expected"),
    [
        (["Run"], ["Build"], Resolved("label", "opex", 0, ("Run",))),
        ([], ["Build"], Resolved("epic_label", "capex", 100, ("Build",))),
        (["Shared"], None, Resolved("label", "mixed", 40, ("Shared",))),
        # An item's conflict is not settled by its epic.
        (["Build", "Run"], ["Build"], Resolved("conflict", labels=("Build", "Run"))),
        ([], ["Build", "Run"], Resolved("epic_conflict", labels=("Build", "Run"))),
        (["misc"], ["misc"], Resolved("epic_unclassified")),
        ([], UNREAD, Resolved("epic_unknown")),
        ([], None, Resolved("no_epic")),
        (UNREAD, ["Build"], Resolved("not_read")),
    ],
)
def test_an_items_own_label_overrides_its_epics(item: Any, epic: Any, expected: Resolved) -> None:
    assert resolve(MAP, item, epic) == expected


@pytest.mark.parametrize(
    ("rows", "code"),
    [
        ([], "entries"),
        ([EntryIn(" ", "capex")], "label"),
        ([EntryIn("x" * 256, "capex")], "label"),
        ([EntryIn("Build", "capex"), EntryIn(" build", "opex")], "label"),
        ([EntryIn("Half", "mixed")], "capex_percent"),
        ([EntryIn("Half", "mixed", 100)], "capex_percent"),
    ],
)
def test_a_map_is_refused_when_invalid(rows: list[EntryIn], code: str) -> None:
    with pytest.raises(ClassificationRefused) as refused:
        entries_of(rows)
    assert refused.value.code == code


def test_capex_and_opex_ignore_a_given_percentage() -> None:
    mapped = entries_of([EntryIn(" Build ", "capex", 5), EntryIn("Run", "opex", 50)])
    assert {k: (e.label, e.capex_percent) for k, e in mapped.items()} == {
        "build": ("Build", 100),
        "run": ("Run", 0),
    }


class Client:
    """Answers group queries: work items for ``work_items`` (or unsupported), legacy epics."""

    def __init__(self, work_items: list[dict[str, Any]] | None, legacy: list[dict[str, Any]]):
        self.work_items, self.legacy, self.queries = work_items, legacy, []

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.queries.append(("workItems" if "workItems(" in query else "epics", variables))
        if "workItems(" in query:
            if self.work_items is None:
                raise UnsupportedField("Field 'workItems' doesn't exist on type 'Group'")
            nodes = [n for n in self.work_items if n["iid"] in variables["iids"]]
            return {"group": {"workItems": {"nodes": nodes}}}
        nodes = [n for n in self.legacy if n["iid"] in variables["iids"]]
        return {"group": {"epics": {"nodes": nodes}}}


def legacy(iid: int, *labels: str) -> dict[str, Any]:
    return {
        "iid": str(iid),
        "title": f"Epic {iid}",
        "webUrl": None,
        "labels": {"nodes": [{"title": t} for t in labels]},
    }


def test_epics_missing_as_work_items_are_read_as_legacy_epics() -> None:
    item = {
        "iid": "1",
        "title": "Portal",
        "widgets": [{"type": "LABELS", "labels": {"nodes": [{"title": "Build"}]}}],
    }
    client = Client([item], [legacy(1, "Old"), legacy(2, "Run")])
    found = epics.read_group(client, "acme", [1, 2])  # type: ignore[arg-type]
    assert [(e["iid"], e["labels"]) for e in found or []] == [(1, ["Build"]), (2, ["Run"])]
    assert client.queries == [
        ("workItems", {"path": "acme", "iids": ["1", "2"]}),
        ("epics", {"path": "acme", "iids": ["2"]}),
    ]


def test_without_group_work_items_legacy_epics_are_read() -> None:
    client = Client(None, [legacy(3, "Build")])
    found = epics.read_group(client, "acme", [3])  # type: ignore[arg-type]
    assert [(e["iid"], e["title"], e["labels"]) for e in found or []] == [(3, "Epic 3", ["Build"])]


def test_epic_references_name_a_group_and_an_iid() -> None:
    for reference, expected in (
        ("acme&5", ("acme", "5")),
        ("acme/team#7", ("acme/team", "7")),
    ):
        found = epics.REFERENCE.match(reference)
        assert found is not None and (found["path"], found["iid"]) == expected
    assert epics.REFERENCE.match("acme/web!3") is None


def test_a_merge_request_follows_the_issue_it_closes_unless_it_has_a_label() -> None:
    issue = ("Run",)
    assert resolve(MAP, ("Build",), None, via_labels=issue).source == "label"
    assert resolve(MAP, ("Build",), None, via_labels=issue).treatment == "capex"
    assert resolve(MAP, ("Build", "Run"), None, via_labels=issue).source == "conflict"
    followed = resolve(MAP, UNREAD, None, via_labels=issue)
    assert (followed.source, followed.treatment) == ("label", "opex")
    assert resolve(MAP, ("misc",), ("Build",), via_labels=()).source == "epic_label"
    assert resolve(MAP, (), None, via_labels=UNREAD).source == "not_read"


def test_time_on_an_epic_is_classified_by_its_own_labels() -> None:
    assert resolve(MAP, ("Build",), None, is_epic=True).source == "label"
    assert resolve(MAP, ("misc",), None, is_epic=True).source == "epic_unclassified"
    assert resolve(MAP, UNREAD, None, is_epic=True).source == "epic_unknown"


def test_only_issues_of_the_merge_requests_project_are_kept() -> None:
    answer = [
        {"iid": 9, "project_id": 100},
        {"iid": 3, "project_id": 100},
        {"iid": 3, "project_id": 100},
        {"iid": 4, "project_id": 7},
        {"iid": True, "project_id": 100},
        "junk",
    ]
    assert merge_requests.closes(answer, 100) == [3, 9]
    assert merge_requests.closes({"message": "x"}, 100) == []
