# DirtLENS · PRTYP 3

One Raspberry Pi camera session drives the utility LCD, an MPV stream, or both. This branch consolidates saved Pi source and subsequent changes. Verify on the utility before replacing a working installation.

## Controls

- Tap to illuminate the RGBW ring for 10 seconds at 128/255. Sampling starts after a half-second settling period.
- Hold for 1 to under 3 seconds and release during sampling to freeze the last displayed frame and send one reading. Repeat to resume. A tap starts a new illuminated sample.
- Hold for 3 seconds to open the shutdown prompt. Release and tap to confirm or wait 10 seconds to cancel.

The N badge and North Wall text are placeholders. The table contains 107 estimated sRGB references across four hue families. Validate with physical chips before relying on the readings.

## Run on the utility

Use the existing Raspberry Pi OS installation with SPI and camera enabled, rpicam-vid, v4l2-ctl, Python 3, NumPy, OpenCV, Pillow 9.1+, gpiozero, spidev and rpi_ws281x. The fixed settings assume an OV5647, focus control on /dev/v4l-subdev1, a button on BCM16 and 12 SK6812 GRBW LEDs on BCM18. The display adapter leaves BCM18 to the ring and assumes the existing independent backlight.

From the checkout, run only one camera process. Stop any existing DirtLENS camera service first. Use the trusted Waveshare Python directory containing lib/LCD_2inch.py. Put the original logo.png beside main.py if available. Otherwise the startup screen uses a text title.

```sh
sudo env DIRTLENS_LCD_PATH="$HOME/LCD_Module_RPI_code/RaspberryPi/python" /usr/bin/python3 main.py --view lcd
```

For boot, the supplied units assume the seven Python files are in /opt/dirtlens and the driver is in /opt/LCD_Module_RPI_code/RaspberryPi/python. Use a systemd Environment override for DIRTLENS_LCD_PATH if needed. Back up existing units before installing replacements. After testing, install dirtlens.service in /etc/systemd/system, reload systemd and enable the unit.

For a manual dual session from the workstation with the boot service stopped, set PI_HOST to the SSH destination. This assumes the same /opt paths and noninteractive sudo. Use --view mpv for streaming alone.

```sh
ssh -T "$PI_HOST" 'sudo -n /usr/bin/python3 /opt/dirtlens/main.py --view dual' |
  mpv --input-terminal=no --profile=low-latency --demuxer=lavf --demuxer-lavf-format=mjpeg --cache=no -
```

## Optional Bluetooth output

Pair through BlueZ. Keep local Bluetooth addresses outside the repository.

- Linux desktop uses RFCOMM channel 11. Set DIRTLENS_PI and DIRTLENS_DESKTOP to the adapter addresses in /etc/dirtlens-bluetooth.conf, one assignment per line. Install and start dirtlens-bluetooth.service on the Pi. On the paired desktop, keep desktop.py and readout.py together and run `python3 desktop.py listen --pi PI_ADDRESS --desktop DESKTOP_ADDRESS`.
- Android test uses Bluetooth Classic channel 7 and python3-gi. With dirtlens.service running, run `sudo /usr/bin/python3 -u phone.py --pi PI_ADDRESS --phone PHONE_ADDRESS` on the Pi. Connect Serial Bluetooth Terminal before taking a new HOLD. The test follows the service journal until Ctrl+C.

## Maintenance

Edit main.py for camera and display, controls.py for input and timing, sampler.py for detection and screen layout, colors.py for references, and readout.py for message formatting. The optional receivers are desktop.py and phone.py. No patch installers run at startup.

Run `python3 tests/check.py` from the checkout for a hardware-free smoke test. It checks synthetic inputs and simulated controls. It never calls poweroff.
