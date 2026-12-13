# Closed-hours returns for borrowed neighborhood items

This path lets an actual bookstore loan reach its declared return box while the
recipient is unavailable, then lets the existing neighborhood process accept
the same item when the recipient becomes available again.

## World configuration

Declare a non-portable `return_box` in the active world's `objects.json`. Its
`return_handoff` block identifies the recipient, accepted lender ring, reachable
place aliases, after-hours policy, and capacity. The daily neighborhood example
declares `bookstore_return_box` at the reading point, accepts bookstore loans,
and is reachable while the shop is closed. Its digest is recorded in the world
package manifest.

```json
{
  "kind": "return_box",
  "object_id": "bookstore_return_box",
  "location_id": "reading_point",
  "name": "旧书店打烊归还箱",
  "portable": false,
  "capacity": 2,
  "return_handoff": {
    "recipient_id": "nukui_shinichi",
    "source_ring": "bookstore",
    "accepts_rings": ["bookstore"],
    "v04_place_aliases": ["bookstore", "reading_point"],
    "after_hours_only": true,
    "accessible_when_closed": true
  }
}
```

## Daily flow and ownership

When a resident holds a real mirrored bookstore loan and the counter is closed,
the daily bridge offers an ordinary outing candidate to the configured place.
After the existing journey reaches that place, the matter scan offers a normal
`RETURN_BORROWED_ITEM` act. Execution rechecks the active loan, recipient and
ring, current resident availability, current place, carried object, box access,
capacity, and observed owner revisions.

The matter owner moves that one object under the box's configured zone and marks
the loan `return_box_pending`. The neighborhood owner retains the lender-side
loan as pending; neither owner records resident receipt at drop-off. The
neighborhood process later accepts pending contents only when the recipient is
available, then updates the same matter object and lender record. Repeated
processing does not create another item or receipt.

The phone projection separates `in_box_pending` from `resident_received` and is
read-only. A pending item does not imply that the resident has seen or accepted
it. Items without an existing matter loan mirror continue through their
established v0.4 return path.

## Verification and limits

`tests/test_v08_after_hours_shared_return.py` uses isolated temporary roots and
controlled candidate selection without model calls. It covers two differently
defined bookstore books and two box configurations, real travel to the box,
physical custody, reload between drop-off and receipt, idempotent intake,
zero-write phone projection, and zero-write refusals for no loan, wrong
recipient, full or unreachable box, and stale observation.

The test proves the deterministic owner and candidate chain. It does not claim
that a natural model independently chooses the outing or drop-off.
