"""Mirror the native air-lobby weapon selections for two independent slots."""
from collections import Counter, defaultdict
from copy import deepcopy
import json
from math import isfinite

CONSOLE, TAG, WATCH, GIVE, PREVIEW = 18, 8, 3, 12, 11
PAYLOAD_SLOTS = ("primaryWeapon1", "primaryWeapon2")


def device_key(o):
    return o["objectId"], o["deviceIndex"]


def event_key(event):
    return device_key(event["deviceInstanceId"]), event["eventName"]


def event_ref(key, name):
    return {"deviceInstanceId": {"objectId": key[0], "deviceIndex": key[1]}, "eventName": name}


def properties(device):
    return json.loads(device["devicePropertyData"])


def set_properties(device, value):
    device["devicePropertyData"] = json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def single(values, description):
    values = list(values)
    if len(values) != 1:
        raise ValueError(f"expected one {description}, got {len(values)}")
    return values[0]


def name(o):
    return o["userDeviceName"].strip().casefold()


def native_item(info):
    populated = [(slot, info[slot]["weaponItem"]["itemId"]) for slot in PAYLOAD_SLOTS
                 if info[slot]["weaponItem"]["itemId"] not in (None, "", "None")]
    return single(populated, "populated primary weapon slot")


def apply_weapons(game, clone_offset=(4000, 0, 0)):
    """Expand the existing loadout catalog into two banks. Mutates only after checks.

    Keep the original footprint for bank one. Translate matching native
    selection chains into bank two, using an unchanged descriptor per weapon.
    """
    if not isinstance(clone_offset, (tuple, list)) or len(clone_offset) != 3 or not all(
            isinstance(v, (int, float)) and isfinite(v) for v in clone_offset) or not any(clone_offset):
        raise ValueError("clone_offset must contain a finite, nonzero game XYZ displacement")
    objects = game["objects"]
    events = game["deviceEventList"]
    devices = {device_key(o): o for o in objects if o["deviceIndex"] >= 0}
    p = {key: properties(o) for key, o in devices.items()}
    by_event = {event_key(e["eventId"]): e for e in events}
    if len(devices) != sum(o["deviceIndex"] >= 0 for o in objects) or len(by_event) != len(events):
        raise ValueError("duplicate source device IDs or source events")
    group = []
    for console in (key for key in devices if key[0] == CONSOLE):
        finished = by_event.get((console, "OnFinishInteract"))
        if not finished:
            continue
        refs = list(map(event_key, finished["relationEventId"]))
        tags = [key for key, action in refs if key[0] == TAG and action == "ActionAddTag"]
        grants = [key for key, action in refs if key[0] == GIVE and action == "ActionProvideItem"]
        if not tags or not grants:
            continue
        tag = single(tags, f"weapon tag from {console}")
        tag_value = p[tag]["tag"]
        watch = single((key for key, props in p.items() if key[0] == WATCH
                        and props.get("bSendOnSpawned")
                        and props.get("applyTarget", {}).get("targetType") == "HasTagPlayer"
                        and props["applyTarget"].get("targetPlayerTag") == tag_value),
                       f"respawn listener for {tag_value}")
        give = single((key for key in grants if name(devices[key]) == name(devices[console])),
                      f"named item giver for {tag_value}")
        slot, item = native_item(p[give]["itemInfo"])
        preview = single((key for key, props in p.items()
                          if key[0] == PREVIEW and name(devices[key]) == name(devices[console])
                          and any(obj.get("itemId") == item for obj in props.get("modItemList", []))),
                         f"native preview for {tag_value}")
        group.append({"console": console, "tag": tag, "watch": watch, "give": give, "preview": preview,
                      "oldSlot": slot, "item": item, "tagValue": tag_value,
                      "label": devices[console]["userDeviceName"].strip()})
    if len(group) != 19 or len({g["item"] for g in group}) != len(group):
        raise ValueError("the source is not the expected 19 distinct native air-lobby choices")
    distinct = ("console", "tag", "watch", "give", "preview")
    group_keys = {g[k] for g in group for k in distinct}
    if len(group_keys) != len(group) * len(distinct):
        raise ValueError("weapon choice groups share a native device")
    new_tags = {"S2_" + g["tagValue"] for g in group}
    if len(new_tags) != len(group) or new_tags & {v.get("tag") for v in p.values()}:
        raise ValueError("the second-bank native tags collide")
    next_index = defaultdict(int)
    for kind, index in devices:
        next_index[kind] = max(next_index[kind], index)
    new_devices, new_group, original_changes, preview_clones = [], [], {}, {}
    for g in group:
        clone = {}
        for field in distinct:
            kind, old_index = key = g[field]
            o = deepcopy(devices[key])
            next_index[kind] += 1
            clone[field] = (kind, next_index[kind])
            o["deviceIndex"] = next_index[kind]
            for axis, delta in zip("xyz", clone_offset):
                o["spawnTransform"]["translation"][axis] += delta
            props = deepcopy(p[key])
            if field == "console":
                o["userDeviceName"] = f"2号位 {g['label']}"
                original_changes[key] = {"userDeviceName": f"1号位 {g['label']}"}
            elif field == "tag":
                props["tag"] = "S2_" + g["tagValue"]
            elif field == "watch":
                props["applyTarget"]["targetPlayerTag"] = "S2_" + g["tagValue"]
            elif field == "give":
                slots = props["itemInfo"]
                if g["oldSlot"] == "primaryWeapon1":
                    slots["primaryWeapon1"], slots["primaryWeapon2"] = slots["primaryWeapon2"], slots["primaryWeapon1"]
                first = deepcopy(props)
                origslots = first["itemInfo"]
                origslots["primaryWeapon1"], origslots["primaryWeapon2"] = (
                    origslots["primaryWeapon2"], origslots["primaryWeapon1"])
                first_obj = deepcopy(devices[key])
                set_properties(first_obj, first)
                original_changes[key] = {"devicePropertyData": first_obj["devicePropertyData"]}
            elif field == "preview":
                preview_clones[key] = clone[field]
            assert device_key(o) == clone[field]
            set_properties(o, props)
            new_devices.append(o)
        new_group.append(clone)
    # Replace the complete weapon decision subgraph only. The original
    # stored several unintended grants in some OnFinish/respawn triggers.
    owned_sources = {g[field] for g in group for field in ("console", "watch")}
    new_events, preview_initialized = [], set()
    for e in events:
        src, _ = event_key(e["eventId"])
        if src in owned_sources:
            continue
        triggers = e["relationEventId"]
        append = []
        for dst, action in map(event_key, triggers):
            if dst in preview_clones and action == "ActionSpawnItem":
                append.append(event_ref(preview_clones[dst], action))
                preview_initialized.add(dst)
        new_events.append({**e, "relationEventId": [*triggers, *append]} if append else e)
    if set(preview_clones) != preview_initialized:
        raise ValueError("at least one source preview did not have a native spawn initializer")
    for bank in (group, new_group):
        for g in bank:
            new_events += [
                {"eventId": event_ref(g["console"], "OnFinishInteract"), "relationEventId": [
                    *[event_ref(other["tag"], "ActionRemoveTag") for other in bank if g is not other],
                    event_ref(g["tag"], "ActionAddTag"),
                    event_ref(g["give"], "ActionProvideItem"),
                ]},
                {"eventId": event_ref(g["watch"], "TriggerEvent"),
                 "relationEventId": [event_ref(g["give"], "ActionProvideItem")]},
            ]
    action_counts = Counter()
    for e in new_events:
        action_counts[event_key(e["eventId"])[0]] += len(e["relationEventId"])
    if len(devices) + len(new_devices) > 1100 or max(action_counts.values()) > 100:
        raise ValueError("native device or action limits exceeded")
    new_objects = [{**o, **original_changes[device_key(o)]} if device_key(o) in original_changes
                   else o for o in objects] + new_devices
    game["objects"] = new_objects
    game["deviceEventList"] = new_events
    return {
        "choices_per_slot": len(group),
        "new_devices": len(new_devices),
        "weapon_item_ids": [g["item"] for g in group],
        "offset_cm": list(clone_offset),
        "max_actions_per_device": max(action_counts.values()),
    }
