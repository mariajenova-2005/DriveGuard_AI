import numpy as np
from computer_vision.gesture import GestureController, classify

MCP = {"index": (.42, .70), "middle": (.50, .68), "ring": (.58, .70), "pinky": (.65, .74)}


def hand(ext, thumb="tucked"):
    lm = np.zeros((21, 2)); lm[0] = (.5, .9)
    for i, (name, m) in enumerate(MCP.items()):
        b = 5 + 4 * i
        lm[b] = m
        if ext.get(name):
            lm[b + 1] = (m[0], m[1] - .08); lm[b + 2] = (m[0], m[1] - .14); lm[b + 3] = (m[0], m[1] - .20)
        else:
            lm[b + 1] = (m[0], m[1] - .07); lm[b + 2] = (m[0], m[1] - .02); lm[b + 3] = (m[0], m[1] + .02)
    lm[1], lm[2] = (.45, .85), (.41, .80)
    lm[3], lm[4] = {"tucked": ((.44, .74), (.46, .72)), "side": ((.30, .74), (.20, .70)),
                    "up": ((.38, .62), (.36, .48))}[thumb]
    return lm


def test_static_gestures():
    allf = dict(index=1, middle=1, ring=1, pinky=1)
    assert classify(hand(allf, "side")) == "open_palm"
    assert classify(hand({}, "up")) == "thumbs_up"
    assert classify(hand({"index": 1})) == "one_finger"
    assert classify(hand({"index": 1, "middle": 1})) == "two_fingers"
    p = hand({"middle": 1, "ring": 1, "pinky": 1}); p[4] = p[8] + (.02, .02)
    assert classify(p) == "pinch"
    assert classify(hand({})) is None


def test_hold_and_actions():
    g = GestureController(); t = 0.0
    for _ in range(20):
        t += .05; g.update(t, hand({}, "up"))
    assert g.event["name"] == "thumbs_up" and g.state(t)["acknowledged"]
    t += 2
    for _ in range(20):
        t += .05; g.update(t, hand(dict(index=1, middle=1, ring=1, pinky=1), "side"))
    assert g.state(t)["silenced"]


def test_wave_triggers_emergency_and_two_fingers_cancels():
    g = GestureController(); t = 0.0
    for i in range(40):
        t += .04; h = hand(dict(index=1, middle=1, ring=1, pinky=1), "side"); h += (0.09 * np.sin(i * 0.9), 0)
        g.update(t, h)
    assert g.state(t)["emergency"]
    t += 2; g.inject("two_fingers", t)
    assert not g.state(t)["emergency"]
