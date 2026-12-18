"""Eight shared ground beacons, not a marker on the respawning player.

Native references: 第五风格.pugc (#33 PointLight with phase None),
听声辩位反应练习.pugc (#10 TriggerTime -> #33 DeactivateDevice),
Training mode by Swyp93 v.1.5.pugc (#10's 2-second widgetless timer),
and 双木0进阶练枪图.pugc (ordered StopTimer then StartTimer).
"""
from collections import Counter
from copy import deepcopy
import json

from ugc_sky_speed import _append_link, _device, _point, _ref, SPAWN_EVENT
from weapon_transform import event_key, properties

# Fixed lamps offset 80 cm above existing raised floor props; the selected
# group of spawn indices determines which stationary surface is illuminated.
GROUND_ENEMY_DETECTION_CM = 1400

SECTORS = (
    ("NW", (29873, 56118, 1642), (7, 9, 22, 23)),
    ("W", (31957, 50213, 1662), (10, 12, 25, 26, 27, 28, 29, 32)),
    ("N", (33181, 56199, 1664), (5, 6, 8, 11, 20, 21)),
    ("CENTER", (34164, 54620, 1402), (13, 14, 16, 18, 33)),
    ("S", (35487, 47674, 1717), (15, 17, 30, 31, 45)),
    ("E", (37603, 53588, 1867), (40, 42, 43, 47, 48)),
    ("NE", (38962, 56341, 1714), (39, 41, 44)),
    ("SE", (40093, 49199, 1993), (46, 49, 50)),
)


def apply_signals(game, standby):
    okey = lambda o: (o["objectId"], o["deviceIndex"])
    routes = game["deviceEventList"]
    objects = game["objects"]
    native = {okey(o): o for o in objects if o["deviceIndex"] >= 0}
    before = deepcopy(routes)
    spawns = [o for k, o in native.items() if k[0] == 2 and _point(o)[2] < 5000]
    assert len(spawns) == 39 and game["gameRuleData"]["respawnInvincibleDuration"] == 4
    assert not any(o["userDeviceName"].startswith("RESPAWN SIGNAL ") for o in native.values())
    first = {kind: 1 + max((i for t, i in native if t == kind), default=0)
             for kind in (10, 33)}
    groups = Counter()
    sectors = {j: i for i, (_, _, members) in enumerate(SECTORS) for j in members}
    assert len(sectors) == sum(len(m) for _, _, m in SECTORS) == 39
    startup = ((9, 1), "TriggerEventOnCondition")
    for i, (label, pos, _) in enumerate(SECTORS):
        light, timer = (33, first[33] + i), (10, first[10] + i)
        objects += [
            _device(light, f"RESPAWN SIGNAL {label}", pos, dict(
                lightType="PointLight", intensity=1000000, lightColor="Yellow",
                attenuationRadius=1000, bCastShadows=False, activationRoundPhase="None")),
            _device(timer, f"RESPAWN SIGNAL TIMER {label}", pos, dict(
                repeatCount=1, intervalSecond=2, bShowWidget=False, timeFormat="Sec",
                widgetLoc="Center", endWarningSoundPlayCount=0, bPlayEndSound=False,
                activationRoundPhase="DeviceCreation")),
        ]
        _append_link(routes, _ref(timer, "TriggerTime"), _ref(light, "DeactivateDevice"))
        _append_link(routes, standby, _ref(timer, "StopTimer"))
        _append_link(routes, standby, _ref(light, "DeactivateDevice"))
    changed = {}
    for o in spawns:
        cfg = properties(o)
        assert cfg["activationRoundPhase"] == "None" and cfg["enemyDetectionSize"] == 300
        cfg["enemyDetectionSize"] = GROUND_ENEMY_DETECTION_CM
        o["devicePropertyData"] = json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))
        i = sectors[o["deviceIndex"]]
        groups[i] += 1
        light, timer = (33, first[33] + i), (10, first[10] + i)
        start = _ref(okey(o), SPAWN_EVENT)
        changed[event_key(start)] = [
            (light, "ActivateDevice"), (timer, "StopTimer"), (timer, "StartTimer")]
        for dst, action in changed[event_key(start)]:
            _append_link(routes, start, _ref(dst, action))
    assert set(groups) == set(range(len(SECTORS))) and min(groups.values()) >= 3

    new = {event_key(r["eventId"]): list(map(event_key, r["relationEventId"])) for r in routes}
    for row in before:
        src = event_key(row["eventId"])
        old = list(map(event_key, row["relationEventId"]))
        if src == event_key(standby):
            assert new[src][:len(old)] == old
            assert len(new[src]) - len(old) == len(SECTORS)*2
        else:
            assert new[src] == old + changed.get(src, [])
    assert all(new[((10, first[10]+i), "TriggerTime")] ==
               [((33, first[33]+i), "DeactivateDevice")] for i in range(len(SECTORS)))
    assert not any(k[0] in (10, 33) for k, _ in new[startup])
    counts = Counter()
    for (k, _), dest in new.items():
        counts[k] += len(dest)
    assert max(counts.values()) <= 100
    return groups
