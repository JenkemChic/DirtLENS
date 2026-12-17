"""Automatic significant-region sampling; thresholds require field validation."""

from controls import ButtonEvents, TimedRing
from readout import publish
from colors import colors
import time
import cv2
import numpy as np


class RegionSampler:
    MAX_REFERENCE_DELTA_E = 20.0  # Tune after camera calibration.
    MIN_SEPARATION = 12.0  # CIE76, float Lab
    ANALYSIS_INTERVAL = 0.25

    def __init__(self):
        self._held_display = self._last_display = None
        rows = colors
        self.names = [r[0] for r in rows]
        values = np.array([r[3:6] for r in rows], dtype=np.float32)
        if not np.isfinite(values).all() or (values < 0).any() or (values > 255).any():
            raise ValueError("Invalid RGB reference table")
        self.reference_lab = cv2.cvtColor(values[:, None, :] / 255, cv2.COLOR_RGB2LAB)[
            :, 0
        ]
        self.results = []
        self.last_analysis = -float("inf")
        self.last_shape = None

    def match(self, rgb):
        lab = cv2.cvtColor(
            np.array(rgb, dtype=np.float32).reshape(1, 1, 3) / 255, cv2.COLOR_RGB2LAB
        )[0, 0]
        if not bool(self.background_allowed(lab)):
            return None, lab
        distances = np.linalg.norm(self.reference_lab - lab, axis=1)
        idx = int(distances.argmin())
        if distances[idx] > self.MAX_REFERENCE_DELTA_E:
            return None, lab
        return self.names[idx], lab

    def background_allowed(self, lab):
        lightness = lab[..., 0]
        chroma = np.linalg.norm(lab[..., 1:3], axis=-1)
        reference_chroma = np.linalg.norm(self.reference_lab[:, 1:3], axis=1)
        # Preserve every reference in this table, including its pale browns.
        neutral_limit = min(9.0, max(0.0, float(reference_chroma.min()) - 2.0))
        near_neutral = chroma < neutral_limit
        near_black = lightness < 12.0
        bright_paper = (lightness >= 88.0) & (chroma <= 25.0)
        return ~(near_neutral | near_black | bright_paper)

    def supported_colors(self, lab):
        # Work in bounded chunks rather than allocating a full image x table
        # distance array on the Pi. Threshold is a tolerance, not exact HEX equality.
        flat = np.ascontiguousarray(lab.reshape(-1, 3), dtype=np.float32)
        accepted = np.empty(len(flat), dtype=bool)
        limit = self.MAX_REFERENCE_DELTA_E**2
        for start in range(0, len(flat), 512):
            chunk = flat[start : start + 512]
            diff = chunk[:, None, :] - self.reference_lab[None, :, :]
            squared = np.einsum("ijk,ijk->ij", diff, diff)
            accepted[start : start + len(chunk)] = squared.min(axis=1) <= limit
        return accepted.reshape(lab.shape[:2]) & self.background_allowed(lab)

    def detect(self, rgb):
        h, w = rgb.shape[:2]
        small_w = 160
        small_h = max(32, round(h * small_w / w))
        small = cv2.resize(rgb, (small_w, small_h), interpolation=cv2.INTER_AREA)
        smooth = cv2.medianBlur(small, 5)
        lab = cv2.cvtColor(smooth.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
        # Reject colors too far from every entry before locating regions.
        valid = self.supported_colors(lab)
        valid &= ~((smooth.min(axis=2) >= 248) | (smooth.max(axis=2) <= 5))
        samples = lab[valid]
        if len(samples) < lab.shape[0] * lab.shape[1] * 0.20:
            return []
        # Deterministic two-cluster fit. Chromatic channels have greater influence
        # so texture and illumination gradients are less likely to become a region.
        features = samples.copy()
        features[:, 0] *= 0.8
        cv2.setRNGSeed(123)
        _, labels, _ = cv2.kmeans(
            features,
            2,
            None,
            (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 25, 0.1),
            3,
            cv2.KMEANS_PP_CENTERS,
        )
        maps = np.full(valid.shape, -1, dtype=np.int32)
        maps[valid] = labels[:, 0]
        centers = [np.mean(samples[labels[:, 0] == i], axis=0) for i in range(2)]
        counts = [np.count_nonzero(maps == i) for i in range(2)]
        order = np.argsort(counts)[::-1]
        delta = float(np.linalg.norm(centers[0] - centers[1]))
        # Significance is relative to supported sample pixels, not white page
        # margins. A small absolute floor still excludes tiny isolated marks.
        retaining_two = len(self.results) == 2
        share_limit = 0.14 if retaining_two else 0.18
        separation_limit = 9.0 if retaining_two else self.MIN_SEPARATION
        two = (
            min(counts) / len(samples) >= share_limit
            and min(counts) / valid.size >= 0.06
            and delta >= separation_limit
        )
        masks = [(maps == i) for i in order] if two else [maps == order[0]]
        candidates = []
        for mask in masks:
            binary = mask.astype(np.uint8)
            binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            n, comps, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
            if n <= 1:
                continue
            component = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            area = stats[component, cv2.CC_STAT_AREA] / valid.size
            if area < 0.06 or stats[component, cv2.CC_STAT_AREA] / len(samples) < 0.10:
                continue
            region = (comps == component).astype(np.uint8)
            # Add zero border so edge-touching regions have finite clearances.
            dist = cv2.distanceTransform(np.pad(region, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
            clearance = float(dist.max())
            if clearance < 5:
                continue
            # Choose a deep interior point nearest image center, never the
            # centroid of a concave region which may fall outside that region.
            yy, xx = np.where(dist >= clearance * 0.92)
            best = np.argmin((xx - small_w / 2) ** 2 + (yy - small_h / 2) ** 2)
            sx, sy = int(xx[best]), int(yy[best])
            px = (sx + 0.5) * w / small_w
            py = (sy + 0.5) * h / small_h
            radius = max(2, int(min(clearance * 0.65, 10) * w / small_w))
            cx, cy = int(px), int(py)
            y0, y1 = max(0, cy - radius), min(h, cy + radius + 1)
            x0, x1 = max(0, cx - radius), min(w, cx + radius + 1)
            ys, xs = np.ogrid[y0:y1, x0:x1]
            circle = (xs - cx) ** 2 + (ys - cy) ** 2 <= radius**2
            mean = rgb[y0:y1, x0:x1][circle].mean(axis=0)
            notation, sampled_lab = self.match(mean)
            if notation is None:
                continue
            candidates.append(
                dict(
                    center=(cx, cy),
                    radius=radius,
                    rgb=mean,
                    lab=sampled_lab,
                    label=notation,
                    area=area,
                )
            )
        return candidates

    def update(self, candidates):
        # Only current-frame detections are displayed; no stale second reading.
        candidates = list(candidates)
        if len(candidates) == 2 and self.results:
            if len(self.results) == 2:
                direct = sum(
                    np.linalg.norm(candidates[i]["lab"] - self.results[i]["lab"])
                    for i in range(2)
                )
                swapped = sum(
                    np.linalg.norm(candidates[1 - i]["lab"] - self.results[i]["lab"])
                    for i in range(2)
                )
                if swapped < direct:
                    candidates.reverse()
            else:
                distances = [
                    np.linalg.norm(c["lab"] - self.results[0]["lab"])
                    for c in candidates
                ]
                if min(distances) < 15 and distances[1] < distances[0]:
                    candidates.reverse()
        # Each candidate already passed size, connectedness, clearance and
        # color-support checks. Do not require three consecutive two-counts.
        self.results = candidates

    def _draw_wall_badge(self, canvas):
        badge = np.zeros((60, 40, 3), dtype=np.uint8)
        mask = np.zeros((60, 40), dtype=np.uint8)
        outline = np.array([(19, 1), (38, 16), (38, 58), (1, 58), (1, 16)], np.int32)
        cv2.fillPoly(mask, [outline], 255)
        badge[:, 20:] = 255
        letter = np.zeros((60, 40), dtype=np.uint8)
        # Square-ended, bold N with a continuous diagonal.
        cv2.rectangle(letter, (8, 19), (13, 40), 255, -1)
        cv2.rectangle(letter, (27, 19), (32, 40), 255, -1)
        cv2.fillPoly(
            letter, [np.array([(9, 19), (15, 19), (31, 40), (25, 40)], np.int32)], 255
        )
        badge[letter > 0] = 255 - badge[letter > 0]
        badge[44:51, 2:20] = 255
        badge[44:51, 20:38] = 0
        badge[51:58, 2:20] = 0
        badge[51:58, 20:38] = 255
        cv2.polylines(badge, [outline], True, (255, 255, 255), 1)
        badge = cv2.resize(badge, (80, 120), interpolation=cv2.INTER_NEAREST)
        mask = cv2.resize(mask, (80, 120), interpolation=cv2.INTER_NEAREST)
        h, w = self.last_shape[:2]
        scale = min(480 / w, 480 / h)
        vw, vh = round(w * scale), round(h * scale)
        ox, oy = 160 + (480 - vw) // 2, (480 - vh) // 2
        # Shared canvas is twice the LCD resolution: 32px right / 16px top.
        x, y = ox + vw - 80 - 64, oy + 32
        x = max(0, min(x, canvas.shape[1] - 80))
        y = max(0, min(y, canvas.shape[0] - 120))
        target = canvas[y : y + 120, x : x + 80]
        target[mask > 0] = badge[mask > 0]

    def _process_sampling(self, rgb, toggle):
        now = time.monotonic()
        if toggle:
            if self._held_display is None and self._last_display is not None:
                # Hold the complete last displayed frame, including its labels
                # and circles. Continue consuming camera frames while paused.
                self._held_display = self._last_display.copy()
                cv2.rectangle(self._held_display, (172, 6), (304, 36), (0, 0, 0), -1)
                cv2.putText(
                    self._held_display,
                    "HOLD",
                    (180, 29),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )
                self._draw_wall_badge(self._held_display)
                publish([r["label"] for r in self.results[:2]])
                return self._held_display.copy()
        if rgb.shape != self.last_shape:
            self.results = []
            self.last_shape = rgb.shape
            self.last_analysis = -float("inf")
        if now - self.last_analysis >= self.ANALYSIS_INTERVAL:
            self.update(self.detect(rgb))
            self.last_analysis = now
        self._last_display = self.render(rgb)
        return self._last_display.copy()

    def render(self, rgb):
        # Exactly 640x480 output, preserving the full camera aspect ratio.
        canvas = np.zeros((480, 640, 3), dtype=np.uint8)
        sidebar = 160
        h, w = rgb.shape[:2]
        scale = min((640 - sidebar) / w, 480 / h)
        vw, vh = round(w * scale), round(h * scale)
        ox, oy = sidebar + (480 - vw) // 2, (480 - vh) // 2
        view = cv2.resize(rgb, (vw, vh), interpolation=cv2.INTER_AREA)
        canvas[oy : oy + vh, ox : ox + vw] = view
        cv2.line(canvas, (sidebar - 1, oy), (sidebar - 1, oy + vh - 1), (70, 70, 70), 1)
        for i, result in enumerate(self.results[:2]):
            cx, cy = result["center"]
            pos = (ox + round(cx * scale), oy + round(cy * scale))
            radius = max(2, round(result["radius"] * scale))
            cv2.circle(canvas, pos, radius, (0, 0, 0), 4)
            cv2.circle(canvas, pos, radius, (255, 255, 255), 2)
            top = oy + i * (vh // 2)
            swatch_height = min(100, max(40, vh // 2 - 76))
            color = tuple(int(x) for x in np.rint(result["rgb"]))
            cv2.rectangle(canvas, (24, top), (135, top + swatch_height - 1), color, -1)
            cv2.rectangle(
                canvas, (24, top), (135, top + swatch_height - 1), (220, 220, 220), 1
            )
            # Hue and value/chroma on separate lines for the small LCD.
            for j, line in enumerate(result["label"].split(" ", 1)):
                font = cv2.FONT_HERSHEY_SIMPLEX
                size = 0.85
                (tw, th), _ = cv2.getTextSize(line, font, size, 2)
                if tw > 144:
                    size *= 144 / tw
                    (tw, th), _ = cv2.getTextSize(line, font, size, 2)
                cv2.putText(
                    canvas,
                    line,
                    ((sidebar - tw) // 2, top + swatch_height + 32 + j * 33),
                    font,
                    size,
                    (255, 255, 255),
                    2,
                    cv2.LINE_AA,
                )
        return canvas

    def attach_button(self, button):
        if not hasattr(self, "_power_button"):
            self._power_button = ButtonEvents(button)

    def _shutdown_panel(self, title, detail):
        canvas = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.rectangle(canvas, (32, 112), (608, 368), (210, 210, 210), 2)
        rows = [(title, 185, 1.0), (detail, 250, 0.65)]
        if title == "Shut down?":
            rows.append(("Wait 10 seconds to cancel", 315, 0.6))
        for text, y, size in rows:
            width = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, size, 2)[0][0]
            cv2.putText(
                canvas,
                text,
                ((640 - width) // 2, y),
                cv2.FONT_HERSHEY_SIMPLEX,
                size,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )
        return canvas

    def _request_poweroff(self):
        import subprocess

        subprocess.run(["systemctl", "--no-block", "poweroff"], check=True, timeout=5)

    def configure_ring(self, strip, color):
        self._timed_ring = TimedRing(strip, color)

    def close_ring(self):
        if hasattr(self, "_timed_ring"):
            self._timed_ring.close()

    def _reset_sample(self):
        self.results = []
        self.last_analysis = -float("inf")
        self._last_display = None

    def _idle_view(self, rgb, message):
        self._reset_sample()
        canvas = self.render(rgb)
        cv2.putText(
            canvas,
            message,
            (172, 29),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        return canvas

    def process(self, rgb):
        now = time.monotonic()
        if not hasattr(self, "_power_mode"):
            self._power_mode = "live"
            self._power_down = None
            self._power_deadline = 0
            self._power_prompt_time = 0
            self._power_confirm_down = None
        events = self._power_button.drain() if hasattr(self, "_power_button") else []
        toggle = False
        started = False
        if self._power_mode == "confirm" and now >= self._power_deadline:
            self._power_mode = "live"
            self._power_down = None
            self._power_confirm_down = None
            events = []
            print("Shutdown cancelled.", flush=True)
        for down, stamp in events:
            if self._power_mode == "live":
                if down:
                    self._power_down = stamp
                elif self._power_down is not None:
                    duration = stamp - self._power_down
                    if duration >= 3.0:
                        self._power_mode = "open"
                    elif duration >= 1.0:
                        toggle = not toggle
                    else:
                        self._timed_ring.start()
                        self._held_display = None
                        self._reset_sample()
                        toggle = False
                        started = True
                        print("LIGHT: 50 percent for 10 seconds.", flush=True)
                    self._power_down = None
            elif self._power_mode == "confirm" and stamp > self._power_prompt_time:
                if down:
                    self._power_confirm_down = stamp
                elif self._power_confirm_down is not None:
                    if stamp - self._power_confirm_down < 1.0:
                        self._power_mode = "pending"
                        self._power_deadline = now + 0.4
                    self._power_confirm_down = None
        if self._power_mode == "live" and self._power_down is not None:
            if now - self._power_down >= 3.0:
                self._power_mode = "open"
                self._power_down = None
        if self._power_mode == "open":
            self._timed_ring.off()
            self._power_mode = "confirm"
            self._power_prompt_time = now
            self._power_deadline = now + 10
            self._power_confirm_down = None
            print(
                "Shut down? Release, then tap to confirm; wait 10 seconds to cancel.",
                flush=True,
            )
        if self._power_mode == "confirm":
            return self._shutdown_panel("Shut down?", "Release, then tap to confirm")
        if self._power_mode == "pending" and now >= self._power_deadline:
            self._power_mode = "sent"
            try:
                self._request_poweroff()
                print("Shutdown requested.", flush=True)
            except Exception as error:
                self._power_mode = "error"
                self._power_deadline = now + 5
                print("Shutdown failed: " + str(error), flush=True)
        if self._power_mode in ("pending", "sent"):
            return self._shutdown_panel("Shutting down...", "Please wait")
        if self._power_mode == "error":
            if now < self._power_deadline:
                return self._shutdown_panel("Shutdown failed", "Check the service log")
            self._power_mode = "live"
        lit, since = self._timed_ring.state()
        held = getattr(self, "_held_display", None) is not None
        if toggle and held:
            self._held_display = None
            self._reset_sample()
            toggle = False
            held = False
            print("LIVE: sampling resumed.", flush=True)
        if held:
            return self._held_display.copy()
        if not lit:
            return self._idle_view(rgb, "Tap for light")
        # Discard the pre-light frame and allow illumination to settle.
        if started or now - since < 0.5:
            return self._idle_view(rgb, "Light settling...")
        if toggle and getattr(self, "_last_display", None) is not None:
            return self._process_sampling(rgb, True)
        return self._process_sampling(rgb, False)
