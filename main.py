"""DirtLENS PRTYP 3. One camera and sampler for all display modes."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import cv2
import numpy as np
from PIL import Image
from controls import LatestFrames
from sampler import RegionSampler

BASE = Path(__file__).resolve().parent
CAMERA = [
    "rpicam-vid",
    "--nopreview",
    "--timeout",
    "0",
    "--width",
    "640",
    "--height",
    "480",
    "--framerate",
    "30",
    "--shutter",
    "30000",
    "--gain",
    "1",
    "--awbgains",
    "1.50,1.42",
    "--ccm",
    "2.030626,-0.538436,-0.492199,-0.514448,1.998087,-0.483639,-0.102695,-0.650622,1.753315",
    "--tuning-file",
    "/usr/share/libcamera/ipa/rpi/vc4/ov5647.json",
    "--codec",
    "yuv420",
    "--output",
    "-",
]
FRAME_BYTES = 640 * 480 * 3 // 2


def splash():
    rgb = np.zeros((240, 320, 3), np.uint8)

    def title(text, y, size, weight):
        font = cv2.FONT_HERSHEY_SIMPLEX
        w, h = cv2.getTextSize(text, font, size, weight)[0]
        cv2.putText(
            rgb,
            text,
            ((320 - w) // 2, y + h // 2),
            font,
            size,
            (255, 255, 255),
            weight,
            cv2.LINE_AA,
        )

    title("PRTYP 3", 170, 0.65, 1)
    logo = BASE / "logo.png"
    if not logo.is_file():
        title("DirtLENS", 82, 1.45, 2)
        return Image.fromarray(rgb)
    image = Image.fromarray(rgb)
    with Image.open(logo) as source:
        art = source.convert("RGBA")
        art = art.crop(art.getchannel("A").getbbox())
        art.thumbnail((245, 67), Image.Resampling.LANCZOS)
        image.paste(art, (157 - art.width // 2, 82 - art.height // 2), art)
    return image


def lcd_device():
    sys.path.insert(
        0,
        os.getenv(
            "DIRTLENS_LCD_PATH",
            str(BASE.parent / "LCD_Module_RPI_code/RaspberryPi/python"),
        ),
    )
    from lib import LCD_2inch

    class ExistingBacklight:
        value = 1.0
        frequency = 1000

        def close(self):
            pass

    class Display(LCD_2inch.LCD_2inch):
        def gpio_pwm(self, pin):
            # GPIO18 is already driving the RGBW ring.
            if pin == 18:
                return ExistingBacklight()
            return super().gpio_pwm(pin)

    return Display()


def stop_camera(camera):
    if camera.poll() is None:
        camera.terminate()
        try:
            camera.wait(timeout=3)
        except subprocess.TimeoutExpired:
            camera.kill()
            camera.wait()
    camera.stdout.close()


def run(view, stack):
    video = None
    if view != "lcd":
        sys.stdout.flush()
        video = stack.enter_context(os.fdopen(os.dup(1), "wb"))
        os.dup2(2, 1)
        sys.stdout = sys.stderr
    from gpiozero import Button
    from rpi_ws281x import PixelStrip, Color, ws

    display = None
    if view != "mpv":
        display = lcd_device()
        stack.callback(display.module_exit)
        display.Init()
        display.clear()

    def show(image):
        if display is not None:
            display.ShowImage(image.transpose(Image.Transpose.ROTATE_180))
        if video is not None:
            image.save(video, format="JPEG", quality=85)
            video.flush()

    sampler = RegionSampler()
    strip = PixelStrip(
        12,
        18,
        freq_hz=800000,
        dma=10,
        invert=False,
        brightness=128,
        channel=0,
        strip_type=ws.SK6812_STRIP_GRBW,
    )
    strip.begin()
    sampler.configure_ring(strip, Color)
    stack.callback(sampler.close_ring)
    show(splash())
    time.sleep(2.5)
    button = Button(16, pull_up=True, bounce_time=0.05)
    stack.callback(button.close)
    sampler.attach_button(button)
    subprocess.run(
        ["v4l2-ctl", "-d", "/dev/v4l-subdev1", "--set-ctrl=focus_absolute=1023"],
        check=True,
        stdout=sys.stderr,
    )
    camera = subprocess.Popen(CAMERA, stdout=subprocess.PIPE, bufsize=2 * FRAME_BYTES)
    stack.callback(stop_camera, camera)
    frames = LatestFrames(camera.stdout, FRAME_BYTES)
    while True:
        start = time.monotonic()
        raw = frames.read()
        if not raw:
            raise RuntimeError("Camera stream ended")
        rgb = cv2.cvtColor(
            np.frombuffer(raw, np.uint8).reshape(720, 640), cv2.COLOR_YUV2RGB_I420
        )
        show(
            Image.fromarray(sampler.process(rgb)).resize(
                (320, 240), Image.Resampling.BILINEAR
            )
        )
        time.sleep(max(0, 1 / 15 - (time.monotonic() - start)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--view", choices=["lcd", "mpv", "dual"], default="lcd")
    args = parser.parse_args()

    def stop(*_):
        raise KeyboardInterrupt

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        with ExitStack() as stack:
            run(args.view, stack)
    except (KeyboardInterrupt, BrokenPipeError):
        pass


if __name__ == "__main__":
    main()
