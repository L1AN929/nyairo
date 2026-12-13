"""Synthetic editor fixture, using real matter commands; never a user profile."""
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE.parents[1]))
from components.world.scripts import v08_universal_matter as matter


def prepare(root):
    root = Path(root)
    if (root / "world" / "v08_matter_space.json").exists():
        raise RuntimeError("Fixture setup requires a new empty instance")
    for oid, label in (("empty-cup", "空杯"), ("lamp", "水吧灯")):
        matter.partner_bring_item(root, {"object_id": oid, "label_cn": label, "item_kind": "everyday", "target_parent_id": "home_staging_corner"})
    matter.partner_move_shared_object(root, {"object_id": "empty-cup", "target_parent_id": "kitchen_counter"})


def command(root, action):
    root = Path(root)
    if action == "setup":
        prepare(root)
    elif action == "observe":
        matter.compose_open_act(root, {"intent_cn": "看看空杯现在在哪里", "steps": [{"op": "OBSERVE_OBJECT", "object_id": "empty-cup"}], "operation_key": "fixture-observe-cup"})
    elif action == "corrupt":
        matter.state_path(root).write_text("{bad fixture", encoding="utf-8")
    else:
        raise ValueError(action)
    return {"ok": True}


if __name__ == "__main__":
    print(json.dumps(command(Path(sys.argv[1]), sys.argv[2])))
