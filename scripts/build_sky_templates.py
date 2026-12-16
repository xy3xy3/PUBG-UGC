#!/usr/bin/env python3
"""Build both Steam PUBG UGC templates from the owner's checked-in source maps."""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = "基础.pugc"
SKY_REF = "浅丘林地-50米-空中选枪.pugc"
GROUND_REF = "巷院-40米-空中选枪.pugc"
OUTPUTS = {
    "parachute": "基础-空中选枪-跳伞不复活",
    "respawn": "基础-空中选枪-连续复活",
}


def key(obj):
    return obj["objectId"], obj["deviceIndex"]


def check_export(game):
    ids = [key(o) for o in game["objects"] if o["deviceIndex"] >= 0]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate device instance")
    existing = set(ids)
    routes = set()
    for route in game["deviceEventList"]:
        sources = [route["eventId"], *route["relationEventId"]]
        identity = key(sources[0]["deviceInstanceId"]), sources[0]["eventName"]
        if identity in routes:
            raise ValueError(f"Duplicate source event: {identity}")
        routes.add(identity)
        if not route["relationEventId"]:
            raise ValueError(f"No event targets: {identity}")
        for endpoint in sources:
            if key(endpoint["deviceInstanceId"]) not in existing:
                raise ValueError(f"Dangling event endpoint: {endpoint}")
    for o in game["objects"]:
        for part in o["spawnTransform"].values():
            if not all(math.isfinite(v) for v in part.values()):
                raise ValueError(f"Non-finite transform: {key(o)}")
        if not isinstance(json.loads(o.get("devicePropertyData") or "{}"), dict):
            raise ValueError(f"Non-object device properties: {key(o)}")


def build(source_root: Path, out_dir: Path, check: bool):
    from pugc_toolkit.pugc_codec import decode_raw, encode_raw
    from sky_transform import add_respawn_floor, expand_sky_deck
    from weapon_transform import apply_weapons
    from mode_transform import apply_mode

    base = decode_raw((source_root / SRC).read_bytes())
    sky_ref = decode_raw((source_root / SKY_REF).read_bytes())
    ground_ref = decode_raw((source_root / GROUND_REF).read_bytes())
    if len({base["buildVersion"], sky_ref["buildVersion"], ground_ref["buildVersion"]}) != 1:
        raise ValueError("References use different PUBG build versions")

    common = deepcopy(base)
    deck = expand_sky_deck(common, sky_ref)
    apply_weapons(common, clone_offset=deck["slot2_offset_cm"])
    files = {}
    for mode, name in OUTPUTS.items():
        game = deepcopy(common)
        if mode == "respawn":
            add_respawn_floor(game, ground_ref)
        game = apply_mode(game, mode)
        game["creatorData"]["name"] = name
        check_export(game)
        contents = encode_raw(game)
        if decode_raw(contents) != game:
            raise ValueError("PUGC codec round-trip mismatch")
        files[out_dir / f"{name}.pugc"] = contents
        deck_z = deck["deck_pivot_z_cm"]
        instances = []
        for idx, obj in enumerate(game["objects"]):
            kind = obj["objectId"]
            t = obj["spawnTransform"]["translation"]
            sky = t["z"] >= deck_z - 150
            if sky and kind == 13001:
                assembly = "Sky floor"
            elif sky and kind == 12023:
                assembly = "Sky railing"
            elif sky:
                assembly = "Slot 2" if t["x"] >= deck["slot_seam_x_cm"] else "Slot 1 and lobby"
            else:
                assembly = "Ground and round devices"
            instances.append({"id": f"map-{idx:04d}", "objectId": kind,
                              "assembly": assembly, "zone": "near"})
        receipt = {"schema": 2, "coordinate_space": "game-xyz-cm",
                   "pugc_sha256": sha256(contents).hexdigest(),
                   "instances": instances, "approved_road": {}}
        files[out_dir / f"{name}.pugc.json"] = (
            json.dumps(receipt, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode()
        print(f"{name}: {len(game['objects'])} objects; "
              f"{len(game['deviceEventList'])} event routes; {len(contents)} bytes")
    if check:
        for path, file in files.items():
            if path.read_bytes() != file:
                raise ValueError(f"Generated file differs: {path}")
    else:
        out_dir.mkdir(parents=True, exist_ok=True)
        for path, file in files.items():
            path.write_bytes(file)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolkit", type=Path, required=True,
                        help="Path to the pugcthreejs checkout")
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "templates")
    parser.add_argument("--check", action="store_true", help="Compare with committed exports")
    args = parser.parse_args()
    sys.path.insert(0, str(args.toolkit.resolve()))
    build(args.source_root, args.out_dir, args.check)


if __name__ == "__main__":
    main()
