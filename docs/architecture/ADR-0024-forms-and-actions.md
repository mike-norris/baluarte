# ADR-0024: Forms and actions

- Status: Accepted
- Date: 2026-12-04

## Context

Many forms take free text for things Baluarte already holds: groups, projects, people, controls, labels, tags, templates and currencies. Mistyped values are found only on submit, or not at all. Decisions that wait on a person are spread over the pages of each area, with no count anywhere.

## Decision

- **One queue of waiting decisions, computed, not stored.** It reads the states each area already holds. It applies the same permission and separation-of-duties checks as the action itself, so it never offers what the person may not do.
- **Pickers over free text.** A field that names something Baluarte holds offers it by name, searched within the caller's workspace and permissions. Free text stays for reasons, notes, new names and real patterns, and patterns show what they match.
- **The API does not change for pickers.** They send the values the text fields sent, so existing clients keep working. New endpoints are read-only: the queue, its counts, work item search, and `q` filters on lists.
- **Forms reveal themselves.** Forms open in a side panel or dialog, show a question only when an earlier answer needs it, and name the outcome on their submit button.

## Consequences

- Each area that adds a decision must add it to the queue, or it will wait unseen. The acceptance tests of later milestones check the queue.
- Search endpoints widen what a role can list. Each one is checked against the permission of the page that uses it.
- The queue's counts are read on every page, so they must stay cheap: one query per area, with no per-item work.
