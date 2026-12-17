"""Camera buffering, button events and timed RGBW illumination."""

import time, threading


class LatestFrames:
    """Drain camera continuously; retain only the latest complete YUV frame."""

    def __init__(self, stream, size):
        self.stream, self.size = stream, size
        self.condition = threading.Condition()
        self.frame = None
        self.sequence = 0
        self.consumed = 0
        self.ended = False
        self.error = None
        self.worker = threading.Thread(target=self._capture, daemon=True)
        self.worker.start()

    def _capture(self):
        try:
            while True:
                chunks = []
                remaining = self.size
                while remaining:
                    chunk = self.stream.read(remaining)
                    if not chunk:
                        return
                    chunks.append(chunk)
                    remaining -= len(chunk)
                frame = b"".join(chunks)
                with self.condition:
                    self.frame = frame
                    self.sequence += 1
                    self.condition.notify_all()
        except Exception as error:
            self.error = error
        finally:
            with self.condition:
                self.ended = True
                self.condition.notify_all()

    def read(self):
        with self.condition:
            self.condition.wait_for(
                lambda: self.sequence != self.consumed or self.ended
            )
            if self.sequence != self.consumed:
                self.consumed = self.sequence
                return self.frame
            if self.error is not None:
                raise RuntimeError("Camera reader failed") from self.error
            return b""


class ButtonEvents:
    """Read the existing GPIO button independently of camera processing."""

    def __init__(self, button):
        import queue
        import threading

        self.events = queue.Queue()
        self.button = button
        self.worker = threading.Thread(target=self._watch, daemon=True)
        self.worker.start()

    def _watch(self):
        import time

        try:
            stable = candidate = bool(self.button.is_pressed)
            changed = time.monotonic()
            # Require release if the button was held when the program started.
            ready = not stable
            while True:
                now = time.monotonic()
                value = bool(self.button.is_pressed)
                if value != candidate:
                    candidate, changed = value, now
                if candidate != stable and now - changed >= 0.05:
                    stable = candidate
                    if not stable:
                        ready = True
                    if ready:
                        self.events.put((stable, changed))
                time.sleep(0.01)
        except Exception as error:
            import sys

            print("Button reader stopped: " + str(error), file=sys.stderr, flush=True)

    def drain(self):
        import queue

        result = []
        while True:
            try:
                result.append(self.events.get_nowait())
            except queue.Empty:
                return result


class TimedRing:
    """A single writer for the ring during sampling; deadline independent of frames."""

    def __init__(self, strip, color):
        import threading

        self.strip, self.color = strip, color
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.deadline = 0.0
        self.started = 0.0
        self.closed = False
        self.on = False
        self.error = None
        with self.lock:
            self._write(False)
        self.worker = threading.Thread(target=self._watch, daemon=True)
        self.worker.start()

    def _write(self, on):
        self.strip.setBrightness(128)
        for i in range(self.strip.numPixels()):
            self.strip.setPixelColor(i, self.color(0, 0, 0, 255 if on else 0))
        self.strip.show()
        self.on = on

    def start(self):
        with self.lock:
            if self.closed or self.error:
                raise RuntimeError("Ring timer unavailable: " + str(self.error))
            self._write(True)
            self.started = time.monotonic()
            self.deadline = self.started + 10.0

    def off(self):
        with self.lock:
            self.deadline = 0.0
            self._write(False)

    def state(self):
        with self.lock:
            now = time.monotonic()
            return self.on and now < self.deadline, self.started

    def _watch(self):
        try:
            while not self.stop_event.wait(0.01):
                with self.lock:
                    if self.on and time.monotonic() >= self.deadline:
                        self._write(False)
        except Exception as error:
            self.error = error
            print("Ring timer failed: " + str(error), flush=True)
            try:
                self.off()
            except Exception:
                pass

    def close(self):
        self.stop_event.set()
        self.worker.join(timeout=2)
        with self.lock:
            self.closed = True
            self.deadline = 0.0
            self._write(False)
