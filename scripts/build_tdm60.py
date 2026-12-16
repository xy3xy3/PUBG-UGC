#!/usr/bin/env python3
"""Build the 60×60 m Steam PUBG UGC team arena from the sky-loadout template."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from build_sky_templates import check_export

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("templates/基础-空中选枪-连续复活.pugc")
NAME = "双坡街区-60米-团战"


def sky_objects(game):
    """Inherit the 80×40 m platform and both 19-choice banks unchanged."""
    return [
        obj for obj in game["objects"]
        if obj["spawnTransform"]["translation"]["z"] > 5000
    ]


def build(source, out, check=False):
    from pugc_toolkit.pugc_codec import decode_raw, encode_raw
    from arena60 import apply_arena
    from rules60 import apply_rules

    game = decode_raw(source.read_bytes())
    sky = json.dumps(sky_objects(game), ensure_ascii=False, sort_keys=True)
    spawns = apply_arena(game)
    if Counter(s[0] for s in spawns) != {1: 6, 2: 6}:
        raise ValueError("Expected six ground spawn spots for each team")
    apply_rules(game, spawns)
    if sky != json.dumps(sky_objects(game), ensure_ascii=False, sort_keys=True):
        raise ValueError("TDM transform changed protected sky layout")
    game["creatorData"].update(
        name=NAME, description="60×60 米双队团战。空中双槽选枪，地面复活。",
    )
    check_export(game)
    binary = encode_raw(game)
    if decode_raw(binary) != game:
        raise ValueError("PUGC round-trip mismatch")
    instances = []
    for i, obj in enumerate(game["objects"]):
        kind, pos = obj["objectId"], obj["spawnTransform"]["translation"]
        if pos["z"] > 5000:
            if kind == 13001:
                assembly = "Sky floor"
            elif kind == 12023:
                assembly = "Sky railing"
            else:
                assembly = "Slot 2" if pos["x"] >= 53900 else "Slot 1 and lobby"
        elif kind == 2:
            assembly = "Team ground spawns"
        elif obj["deviceIndex"] > 0:
            assembly = "TDM round logic"
        else:
            assembly = "60 m ground arena"
        instances.append({"id": f"tdm60-{i:04d}", "objectId": kind,
                          "assembly": assembly, "zone": "near"})
    receipt = {"schema": 2, "coordinate_space": "game-xyz-cm",
               "pugc_sha256": sha256(binary).hexdigest(),
               "instances": instances, "approved_road": {}}
    dest = out / f"{NAME}.pugc"
    outputs = {
        dest: binary,
        dest.with_suffix(".pugc.json"):
            (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode(),
    }
    if check:
        for path, data in outputs.items():
            if path.read_bytes() != data:
                raise ValueError(f"Generated file differs: {path}")
    else:
        out.mkdir(parents=True, exist_ok=True)
        for path, data in outputs.items():
            path.write_bytes(data)
    print(f"{dest}: {len(instances)} objects, {len(game['deviceEventList'])} routes; "
          f"SHA256 {receipt['pugc_sha256']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolkit", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=ROOT / SOURCE)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "maps")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(args.toolkit.resolve()))
    build(args.source, args.out_dir, args.check)


if __name__ == "__main__":
    main()
