"""Double the owner's verified-in-file sky deck for two selector lanes.

Use before slot duplication. No external geometry or changes to game events.
"""

from copy import deepcopy
from math import atan2, degrees, isclose

FLOOR_ID = 13001  # native 10m floor, pivot at (-X,+Y) corner
WALL_ID = 12023
DISPLAY_TABLE_ID = 16153
TILE_CM = 1000
LANE_X_OFFSET_CM = 4000
_SELECTOR_KEY = (2, 1)
_LOBBY_OBJECT_IDS = frozenset((1, 2, 3, 8, 9, 11, 12, 18, 20, 16153))


def _xyz(obj):
    p = obj["spawnTransform"]["translation"]
    return tuple(p[k] for k in "xyz")


def _translate(obj, delta):
    p = obj["spawnTransform"]["translation"]
    for k, d in zip("xyz", delta):
        p[k] += d


def _yaw(obj):
    r = obj["spawnTransform"]["rotation"]
    return round(degrees(2 * atan2(r["z"], r["w"]))) % 360


def _selector(game):
    found = [
        obj for obj in game["objects"]
        if (obj["objectId"], obj.get("deviceIndex")) == _SELECTOR_KEY
        and obj.get("userDeviceName", "").upper() == "SELECT"
    ]
    if len(found) != 1:
        raise ValueError("expected one proven SELECT spawner (2,1)")
    return found[0]


def _tile_group(game, select_height):
    """Floor nearest the selector vertically; exclude separate ground tiles."""
    return [
        o for o in game["objects"]
        if o["objectId"] == FLOOR_ID and o.get("deviceIndex", -1) == -1
        and abs(_xyz(o)[2] - select_height) < 45
    ]


def _baselines(reference):
    _, _, sz = _xyz(_selector(reference))
    tiles = _tile_group(reference, sz)
    if len(tiles) != 16:
        raise ValueError("sky reference must have the 4×4 native module")
    tile_coords = [_xyz(t) for t in tiles]
    x0, y0, z0 = map(min, zip(*tile_coords))
    x1, y1 = x0 + LANE_X_OFFSET_CM, y0 + 3 * TILE_CM
    if set(tile_coords) != {(x0+i*TILE_CM, y0+j*TILE_CM, z0) for i in range(4) for j in range(4)}:
        raise ValueError("sky reference floor pivots are not the expected seamless grid")
    walls = [
        o for o in reference["objects"]
        if o["objectId"] == WALL_ID and o.get("deviceIndex", -1) == -1
        and isclose(_xyz(o)[2], z0+500, abs_tol=.01)
        and x0 <= _xyz(o)[0] <= x1 and y0-TILE_CM <= _xyz(o)[1] <= y1
    ]
    by_yaw = {_yaw(o): o for o in walls}
    if len(walls) != 4 or set(by_yaw) != {0, 90, 180, 270}:
        raise ValueError("sky reference does not have the four expected perimeter walls")
    return tiles, by_yaw, (x0, y0-TILE_CM, x1, y1, z0)


def expand_sky_deck(game, sky_reference, *, lock_spawn_to_seam=False):
    """Mutate game before duplication; return deck coordinates for validation.

    sky_reference: owner's 40m/50m native file (e.g. ref2 / ref3).
    game: unmodified sky reference or owner's ground Base (-5,000cm).
    lock_spawn_to_seam is opt-in; proven original spawn remains default.
    Combat/respawn spawn points, rules and links stay untouched.
    """
    selector = _selector(game)
    source_pos = _xyz(selector)
    ref_pos = _xyz(_selector(sky_reference))
    source_tiles = _tile_group(game, source_pos[2])
    refs, walls, (xmin, ymin, xmax, ymax, floor_z) = _baselines(sky_reference)
    source_obj_ids = set()
    dx, dy, dz = (b-a for a,b in zip(source_pos,ref_pos))
    if source_tiles:
        if len(source_tiles) != 16 or (dx,dy,dz) != (0,0,0):
            raise ValueError("operate on an unmodified sky-reference game before slot cloning")
        if {_xyz(x) for x in source_tiles} != {_xyz(x) for x in refs}:
            raise ValueError("current and reference sky decks have different native pivots")
        wall_pivots = {_xyz(w) for w in walls.values()}
        source_walls = [o for o in game["objects"]
                        if o["objectId"] == WALL_ID and o.get("deviceIndex",-1) == -1
                        and _xyz(o) in wall_pivots]
        if len(source_walls) != 4:
            raise ValueError("expected four reference sky walls in the selected native file")
        source_obj_ids = {id(o) for o in source_tiles+source_walls}
        moved = 0
    else:
        if (dx,dy,dz) != (1500, -1500, 5000):
            raise ValueError("ground SELECT must match the original 5,000cm source offset")
        candidates = []
        for obj in game["objects"]:
            x,y,z = _xyz(obj)
            if (obj["objectId"] not in _LOBBY_OBJECT_IDS
                or (obj["objectId"]==2 and obj is not selector)
                or not (xmin-dx <= x <= xmax-dx and ymin-dy <= y <= ymax-dy)
                or abs(z-source_pos[2])>150):
                continue
            candidates.append(obj)
        if len(candidates) < 60 or not any(obj is selector for obj in candidates):
            raise ValueError("ground source does not match the known lobby layout")
        for obj in candidates:
            _translate(obj, (dx,dy,dz))
        moved = len(candidates)

    final = [o for o in game["objects"] if id(o) not in source_obj_ids]
    deck = []
    for off_x in (0, LANE_X_OFFSET_CM):
        for ref in refs:
            o = deepcopy(ref)
            _translate(o, (off_x,0,0))
            deck.append(o)
        for yaw, ref in walls.items():
            # Discard original east and duplicate west (the internal seam).
            if (off_x==0 and yaw==0) or (off_x and yaw==180):
                continue
            o = deepcopy(ref)
            _translate(o, (off_x,0,0))
            deck.append(o)

    if lock_spawn_to_seam:
        # Keep original level and leave empty frontage for both rows.
        s = selector["spawnTransform"]["translation"]
        s["x"] = xmax
        s["y"] = ymax-1000
    def inside_first_lane(o):
        x, y, z = _xyz(o)
        return xmin < x < xmax and ymin < y < ymax and abs(z-ref_pos[2]) < 120

    tables = [o for o in final if o["objectId"] == DISPLAY_TABLE_ID
              and o.get("deviceIndex",-1) == -1 and inside_first_lane(o)]
    consoles = [o for o in final if o["objectId"] == 18 and inside_first_lane(o)]
    if not tables or len(tables) != len(consoles):
        raise ValueError("expected exactly one native display table per selector console")
    table_clones = [deepcopy(o) for o in tables]
    for o in table_clones:
        _translate(o, (LANE_X_OFFSET_CM,0,0))
    if len({_xyz(o) for o in tables+table_clones}) != 2*len(tables):
        raise ValueError("selector display table positions overlap")
    final.extend(table_clones)
    final.extend(deck)
    game["objects"] = final
    return {
        "deck_bounds_xy_cm": (xmin, ymin, xmax+LANE_X_OFFSET_CM, ymax),
        "slot_seam_x_cm": xmax,
        "deck_pivot_z_cm": floor_z,
        "slot2_offset_cm": (LANE_X_OFFSET_CM,0,0),
        "spawn_cm": _xyz(selector),
        "deck_tile_count": 32,
        "perimeter_wall_count": 6,
        "moved_lobby_records": moved,
        "display_table_count_per_lane": len(tables),
    }


def _device(endpoint):
    ident = endpoint["deviceInstanceId"]
    return ident["objectId"], ident["deviceIndex"]


def _start_event(game):
    rows = [
        e for e in game["deviceEventList"]
        if _device(e["eventId"]) == (9,3)
        and e["eventId"].get("eventName") == "TriggerEventOnCondition"
    ]
    if len(rows)!=1:
        raise ValueError("expected exactly one proven START round event")
    return rows[0]


def add_respawn_floor(game, ground_reference):
    """Use the owner's 40m arena's native pad, perimeter, and 12 spawns.

    This intentionally leaves out combat buildings and decorative objects so
    the result is a reusable template. Only call on a Base-derived game with
    the single ground fallback, and before configuring its gameplay rules.
    """
    old = [
        o for o in game["objects"]
        if o["objectId"]==2 and o.get("deviceIndex") != 1
    ]
    if len(old)!=1 or old[0].get("deviceIndex") != 2:
        raise ValueError("current game must still contain the Base ground fallback (2,2)")
    anchors = [
        o for o in ground_reference["objects"]
        if o["objectId"]==2 and o.get("deviceIndex") in range(2,14)
    ]
    if len(anchors)!=12 or {o["deviceIndex"] for o in anchors} != set(range(2,14)):
        raise ValueError("ground reference must have the known twelve distinct spawns")
    z_spawn = _xyz(anchors[0])[2]
    if not all(_xyz(o)[2] == z_spawn for o in anchors):
        raise ValueError("expected the flat 40m-based reference, not the uneven field")

    tiles = [
        o for o in ground_reference["objects"]
        if o["objectId"] == FLOOR_ID and o.get("deviceIndex",-1) == -1
        and abs(_xyz(o)[2] - (z_spawn-29)) < .01
    ]
    if len(tiles) != 16:
        raise ValueError("expected 16 ground floor tiles")
    xmin, y_min_pivot, floor_z = map(min, zip(*(_xyz(o) for o in tiles)))
    xmax = xmin+4*TILE_CM
    ymin = y_min_pivot-TILE_CM
    ymax = ymin+4*TILE_CM
    if set(map(_xyz,tiles)) != {(xmin+i*TILE_CM, y_min_pivot+j*TILE_CM, floor_z) for i in range(4) for j in range(4)}:
        raise ValueError("ground floor pivot grid has a gap or unexpected tile")
    if not all(xmin+150 < x < xmax-150 and ymin+150 < y < ymax-150 for x,y,_ in map(_xyz,anchors)):
        raise ValueError("ground spawn is too close to an edge to provide a safe fallback")
    walls = [
        o for o in ground_reference["objects"]
        if o["objectId"] == WALL_ID and o.get("deviceIndex",-1) == -1
        and 500 < _xyz(o)[2] - floor_z < 700
        and xmin-500 < _xyz(o)[0] < xmax+500
        and ymin-500 < _xyz(o)[1] < ymax+500
    ]
    if len(walls)!=8 or sorted(_yaw(o) for o in walls)!=[0,0,90,90,180,180,270,270]:
        raise ValueError("expected owner's 8-wall 40m perimeter")

    new_link_rows = [
        deepcopy(e) for e in _start_event(ground_reference)["relationEventId"]
        if _device(e)[0]==2 and _device(e)[1] in range(2,14)
        and e.get("eventName") == "ActivateDevice"
    ]
    if len(new_link_rows)!=12 or len({_device(e) for e in new_link_rows})!=12:
        raise ValueError("ground reference missing round signal for one of the starts")
    current_start = _start_event(game)
    fallback = [e for e in current_start["relationEventId"] if _device(e)==(2,2)]
    if len(fallback)!=1 or fallback[0].get("eventName")!="ActivateDevice":
        raise ValueError("current round START must activate a single Base ground fallback")

    game["objects"] = [o for o in game["objects"] if o is not old[0]]
    # The source deck was only 3 cm above the island top at this site.
    # Raise the complete assembly together to avoid grazing the terrain;
    # the 20 cm native slabs still overlap the ground by 3 cm.
    lift_cm = 14
    floor_objects = deepcopy(anchors + tiles + walls)
    for obj in floor_objects:
        _translate(obj, (0, 0, lift_cm))
    game["objects"].extend(floor_objects)
    current_start["relationEventId"] = [
        e for e in current_start["relationEventId"] if _device(e)!=(2,2)
    ] + new_link_rows

    return {
        "ground_deck_bounds_xy_cm": (xmin,ymin,xmax,ymax),
        "ground_deck_pivot_z_cm": floor_z + lift_cm,
        "ground_spawn_z_cm": z_spawn + lift_cm,
        "ground_spawn_count": len(anchors),
        "ground_spawn_min_edge_cm": min(min(x-xmin,xmax-x,y-ymin,ymax-y) for x,y,_ in map(_xyz,anchors)),
    }
