import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unittest.mock import Mock, patch
import main, colors, io, time, numpy as np

s = main.RegionSampler()
s._request_poweroff = Mock()
bad = [r[0] for r in colors.colors if s.match(r[3:])[0] != r[0]]
print("mismatches", bad)
for c in [[255] * 3, [0] * 3, [0, 0, 255], [128] * 3]:
    assert not s.detect(np.full((480, 640, 3), c, np.uint8))
rgb = np.full((480, 640, 3), [155, 113, 55], np.uint8)
rgb[300:] = [214, 198, 175]
s._timed_ring = Mock()
s._timed_ring.state.return_value = (True, time.monotonic() - 1)
s._power_button = Mock()
t = time.monotonic()
s._power_button.drain.side_effect = [
    [],
    [(True, t - 1.2), (False, t)],
    [],
    [(True, t - 1.2), (False, t)],
    [(True, t - 4)],
    [(False, t + 0.1), (True, t + 0.2), (False, t + 0.4)],
]
with patch("sampler.publish") as send:
    s.process(rgb)
    print([r["label"] for r in s.results])
    assert len(s.results) == 2
    held = s.process(rgb)
    assert np.array_equal(held, s.process(rgb * 0))
    s.process(rgb)
    assert s._held_display is None
    send.assert_called_once()
    s.process(rgb)
    assert s._power_mode == "confirm"
    s.process(rgb)
    assert s._power_mode == "pending"
assert main.splash().size == (320, 240)
frames = main.LatestFrames(io.BytesIO(b"abcdX"), 2)
frames.worker.join(timeout=2)
assert frames.read() == b"cd"
assert not bad
