"""HOLD data shared by LCD logging and both Bluetooth clients."""

import time, json, socket, datetime

SOCK = "/run/dirtlens-bluetooth/hold.sock"


def publish(labels):
    readings = "; ".join(f"{i}: {label}" for i, label in enumerate(labels, 1))
    print(
        "HOLD: "
        + (readings or "No supported color detected.")
        + " | Hold 1 second for live view.",
        flush=True,
    )
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as out:
            out.setblocking(False)
            out.sendto(json.dumps([time.time(), labels]).encode(), SOCK)
    except FileNotFoundError:
        pass
    except OSError as error:
        print("Bluetooth unavailable", error, flush=True)


def message(packet):
    stamp, labels = json.loads(packet)
    stamp = (
        datetime.datetime.fromtimestamp(stamp)
        .astimezone()
        .isoformat(timespec="seconds")
    )
    lines = ["DirtLENS | " + stamp, "Wall: North Wall (placeholder)"]
    lines.extend(k + ": " + v for k, v in zip(("Dominant", "Secondary"), labels))
    if not labels:
        lines.append("No supported color detected")
    return ("\n".join(lines) + "\n\n").encode()
