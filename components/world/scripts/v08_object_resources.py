"""Finite, compatible resource transfer; the matter owner commits both sides."""
from collections.abc import Mapping
from typing import Any

try:
    from components.world.scripts import v08_general_object_use as use
except ImportError:  # flat world/scripts entry point
    import v08_general_object_use as use


def pool(obj: Mapping[str, Any], capability_id: str, actor_side: str) -> tuple[Mapping[str, Any], int]:
    caps = (obj.get("use_profile") or {}).get("capabilities") or ()
    cap = next((c for c in caps if c.get("capability_id") == capability_id), None)
    if not cap or cap.get("kind") != "device" or not cap.get("resource_key"):
        raise use.GeneralUseValidationError("RESOURCE_NOT_TRANSFERABLE", "这项用途没有配置可补充资源。", status_code=409)
    if actor_side not in (cap.get("allowed_actors") or ["subject"]):
        raise use.GeneralUseValidationError("FORBIDDEN_ACTOR_SIDE", "你不能操作这项物件用途。", status_code=403)
    state = ((obj.get("use_state") or {}).get("by_capability") or {}).get(capability_id) or {}
    amount = state.get("resource_left", cap.get("resource_initial"))
    capacity = cap.get("resource_capacity")
    if isinstance(amount, bool) or not isinstance(amount, int) or not isinstance(capacity, int) or not 0 <= amount <= capacity:
        raise use.GeneralUseValidationError("RESOURCE_STATE_UNAVAILABLE", "资源余量暂不可确认。", status_code=409)
    return cap, amount


def transfer(source: dict[str, Any], target: dict[str, Any], payload: Mapping[str, Any], *, actor_side: str) -> dict[str, Any]:
    if source.get("object_id") == target.get("object_id"):
        raise use.GeneralUseValidationError("INVALID_RESOURCE_TRANSFER", "请选择另一件物品作为来源。", status_code=409)
    amount = payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or not 1 <= amount <= use.MAX_RESOURCE_VALUE:
        raise use.GeneralUseValidationError("INVALID_FIELDS", "补充数量需为1到999的整数。")
    source_id, target_id = payload.get("source_capability_id"), payload.get("capability_id")
    source_cap, source_left = pool(source, source_id, actor_side)
    target_cap, target_left = pool(target, target_id, actor_side)
    if source_cap["resource_key"] != target_cap["resource_key"]:
        raise use.GeneralUseValidationError("RESOURCE_INCOMPATIBLE", "两件物品的资源规格不兼容。", status_code=409)
    if source_left < amount:
        raise use.GeneralUseValidationError("RESOURCE_SOURCE_INSUFFICIENT", "来源剩余的资源不够。", status_code=409)
    if target_left + amount > target_cap["resource_capacity"]:
        raise use.GeneralUseValidationError("RESOURCE_CAPACITY_EXCEEDED", "补充后会超过这件物品的容量。", status_code=409)
    # No validation remains after this point; caller saves these together.
    use.ensure_use_state(source)["by_capability"][source_id]["resource_left"] = source_left - amount
    use.ensure_use_state(target)["by_capability"][target_id]["resource_left"] = target_left + amount
    return {"op": "TRANSFER_RESOURCE", "status": "applied", "object_id": target["object_id"],
            "source_object_id": source["object_id"], "capability_id": target_id, "source_capability_id": source_id,
            "amount": amount, "resource_key": target_cap["resource_key"],
            "source_resource_left": source_left - amount, "resource_left": target_left + amount,
            "resource_capacity": target_cap["resource_capacity"],
            "status_note_cn": f"已从「{source.get('label_cn') or '来源物件'}」补充 {amount}，当前余量 {target_left + amount}"}


def discover_transfers(objects: Mapping[str, Mapping[str, Any]], actor_side: str) -> list[dict[str, Any]]:
    """Only a depleted usable capability suggests a small refill, never a quota."""
    pools = []
    for oid in sorted(objects):
        obj = objects[oid]
        if obj.get("consumed") or obj.get("discarded") or obj.get("returned_out"):
            continue
        for cap in (obj.get("use_profile") or {}).get("capabilities", ()):
            if not cap.get("resource_key"):
                continue
            try:
                _, left = pool(obj, cap.get("capability_id"), actor_side)
            except use.GeneralUseValidationError:
                continue
            pools.append((obj, cap, left))
    rows = []
    for target, cap, left in pools:
        state = ((target.get("use_state") or {}).get("by_capability") or {}).get(cap["capability_id"]) or {}
        next_mode = use.device_target_mode(cap, state)
        cost = use.device_mode_cost(cap, next_mode)
        if cost <= left or cost > cap["resource_capacity"]:
            continue
        for source, source_cap, source_left in pools:
            if source["object_id"] == target["object_id"] or not source.get("parent_id") or source.get("parent_id") != target.get("parent_id"):
                continue
            if source_cap["resource_key"] != cap["resource_key"] or source_left < cost-left:
                continue
            oid, cid = target["object_id"], cap["capability_id"]
            label = str(target.get("label_cn") or "物件")
            rows.append({"object_id": oid, "capability_id": cid, "capability_kind": "device",
                         "target_ref": f"v08_matter:use:{oid}:{cid}:refill:{source['object_id']}",
                         "title_hint": f"「{label}」余量不足，手边有兼容来源可补充"[:120],
                         "availability_basis": "MATTER_USE_PROFILE_RESOURCE_TRANSFER",
                         "open_act_payload": {"intent_cn": f"给「{label}」补充一次可用的资源"[:120],
                            "steps": [{"op":"TRANSFER_RESOURCE","object_id":oid,"capability_id":cid,
                                       "source_object_id":source["object_id"],"source_capability_id":source_cap["capability_id"],"amount":cost-left}]}})
            break
    return rows
