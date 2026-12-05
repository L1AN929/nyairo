# Agent Note: Default profile backup boundary

Status: implemented

## Problem

When the default `~/.hermes` profile is selected for an update backup, its `profiles/` directory can contain other independently managed profiles that are not part of the update. Recursively copying that subtree duplicates unrelated configuration, credentials, history, and memory into the update backup.

## Decision

The archive filter omits the top-level `profile/profiles` entry only when the selected home resolves to the default `~/.hermes` path. Each explicitly selected named profile is archived separately and retains its own contents, including a nested directory also named `profiles`.

## Alternatives considered

- Omitting every directory named `profiles` would prune unrelated data from named profiles that the update explicitly selected.
- Relying only on the selected profile list would preserve the nested default profile collection because the default home itself is a valid selected profile.

## Consequences

The default archive no longer duplicates sibling profiles. Named profiles remain complete. Archive membership depends on the resolved default-home identity and its root-relative top-level entry, so the test checks both the default and selected named archive.

The regression test builds temporary default and named profiles, includes an unrelated unselected sibling, and verifies the tar member lists for both selected homes.
