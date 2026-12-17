"""Run serve on the Pi and listen on the paired Linux desktop."""

import argparse, os, socket, select, subprocess
from pathlib import Path
from readout import SOCK, message

CHANNEL = 11
READY = Path(SOCK).with_name("direct-ready")


def radio():
    s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    # Linux SOL_BLUETOOTH, BT_SECURITY, medium (authenticated link with encryption).
    s.setsockopt(274, 4, bytes([2, 0]))
    return s


def server():
    s = radio()
    s.bind((PI, CHANNEL))
    s.listen(2)
    return s


def prepare_radio():
    # The real test is the authenticated socket. Management tools are optional.
    try:
        info = subprocess.run(
            ["btmgmt", "-i", "hci0", "info"],
            capture_output=True,
            text=True,
            check=True,
            timeout=2,
        )
        flags = next(
            (
                line.partition(":")[2].split()
                for line in info.stdout.splitlines()
                if "current settings:" in line
            ),
            None,
        )
        if flags is None:
            return
        if "powered" not in flags:
            subprocess.run(["bluetoothctl", "power", "on"], check=True, timeout=3)
        if "connectable" not in flags:
            subprocess.run(
                ["btmgmt", "-i", "hci0", "connectable", "on"], check=True, timeout=2
            )
    except (OSError, subprocess.SubprocessError) as e:
        print("Optional radio check skipped:", e, flush=True)


def serve():
    prepare_radio()
    with server() as listener, socket.socket(
        socket.AF_UNIX, socket.SOCK_DGRAM
    ) as local:
        Path(SOCK).unlink(missing_ok=True)
        local.bind(SOCK)
        READY.write_text(str(os.getpid()))
        print("Direct RFCOMM ready on channel", CHANNEL, flush=True)
        peer = None
        while True:
            ready = select.select([listener, local] + ([peer] if peer else []), [], [])[
                0
            ]
            if listener in ready:
                try:
                    new, addr = listener.accept()
                    if addr[0].upper() != PC:
                        new.close()
                        continue
                    new.settimeout(2)
                    new.sendall(b"DirtLENS - TEST OK | Waiting for HOLD\n")
                    if peer:
                        peer.close()
                    peer = new
                    print("Desktop connected", flush=True)
                except OSError as e:
                    print("Accept failed", e, flush=True)
            try:
                if peer and peer in ready and not peer.recv(256):
                    peer.close()
                    peer = None
                if local in ready:
                    data = local.recv(4096)
                    if peer:
                        peer.sendall(message(data))
                        print("HOLD sent", flush=True)
                    else:
                        print("HOLD skipped, desktop disconnected", flush=True)
            except OSError as e:
                print("Link error", e, flush=True)
                if peer:
                    peer.close()
                peer = None
            except (ValueError, TypeError, OverflowError) as e:
                print("Bad HOLD packet", e, flush=True)


def connect():
    s = radio()
    s.settimeout(12)
    s.bind((PC, 0))
    s.connect((PI, CHANNEL))
    return s


def listen():
    with connect() as s, s.makefile("rb") as f:
        first = f.readline(256)
        if not first.startswith(b"DirtLENS - TEST OK"):
            raise RuntimeError("No bridge greeting")
        print(first.decode().strip(), flush=True)
        s.settimeout(None)
        for line in f:
            print(
                "".join(c for c in line.decode(errors="replace") if c.isprintable()),
                flush=True,
            )
        raise RuntimeError("Bluetooth disconnected. Run listen again.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["serve", "listen"])
    parser.add_argument("--pi", default=os.getenv("DIRTLENS_PI"))
    parser.add_argument("--desktop", default=os.getenv("DIRTLENS_DESKTOP"))
    args = parser.parse_args()
    if not args.pi or not args.desktop:
        parser.error("Provide --pi and --desktop Bluetooth addresses")
    PI, PC = args.pi.upper(), args.desktop.upper()
    try:
        (serve if args.mode == "serve" else listen)()
    except KeyboardInterrupt:
        pass
