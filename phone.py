"""Optional Android Bluetooth Classic serial session for the running LCD service."""

import argparse, json, os, re, signal, socket, subprocess, threading
from gi.repository import Gio, GLib
from readout import message

UUID = "00001101-0000-1000-8000-00805f9b34fb"
PROFILE = "/org/dirtlens/PhoneTest"
XML = """<node><interface name="org.bluez.Profile1">
<method name="Release"/>
<method name="NewConnection"><arg type="o" direction="in"/><arg type="h" direction="in"/><arg type="a{sv}" direction="in"/></method>
<method name="RequestDisconnection"><arg type="o" direction="in"/></method>
</interface></node>"""
SDP = """<record>
<attribute id="0x0001"><sequence><uuid value="0x1101"/></sequence></attribute>
<attribute id="0x0004"><sequence><sequence><uuid value="0x0100"/></sequence>
<sequence><uuid value="0x0003"/><uint8 value="7"/></sequence></sequence></attribute>
<attribute id="0x0005"><sequence><uuid value="0x1002"/></sequence></attribute>
<attribute id="0x0009"><sequence><sequence><uuid value="0x1101"/><uint16 value="0x0102"/></sequence></sequence></attribute>
<attribute id="0x0100"><text value="DirtLENS"/></attribute></record>"""


def reading(line):
    event = json.loads(line)
    text = event.get("MESSAGE", "")
    if not isinstance(text, str) or not text.startswith("HOLD: "):
        return
    labels = re.findall(
        r"(?:^|;\s*)[12]:\s*([0-9.]+[A-Z]+\s+[0-9.]+/[0-9.]+)", text[6:]
    )
    if not labels and "No supported color" not in text:
        print("Unexpected HOLD format. Check the LCD service log.")
        return
    return message(
        json.dumps([int(event["__REALTIME_TIMESTAMP"]) / 1e6, labels])
    ).replace(b"\n", b"\r\n")


def main():
    if os.geteuid():
        raise SystemExit("Run with sudo on the Pi.")
    subprocess.run(
        ["systemctl", "is-active", "--quiet", "dirtlens.service"], check=True
    )
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    loop = GLib.MainLoop()

    def call(dest, path, iface, method, args=None):
        return bus.call_sync(
            dest, path, iface, method, args, None, Gio.DBusCallFlags.NONE, 6000, None
        ).unpack()

    V = GLib.Variant
    owner = call(
        "org.freedesktop.DBus",
        "/org/freedesktop/DBus",
        "org.freedesktop.DBus",
        "GetNameOwner",
        V("(s)", ("org.bluez",)),
    )[0]

    def devices():
        return call(
            "org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"
        )[0]

    def paired():
        return any(
            d.get("Address") == PHONE and d.get("Paired")
            for obj in devices().values()
            for d in [obj.get("org.bluez.Device1", {})]
        )

    (adapter,) = [
        obj["org.bluez.Adapter1"]
        for obj in devices().values()
        if obj.get("org.bluez.Adapter1", {}).get("Address") == PI
    ]
    peer = None
    watch = None

    def drop():
        nonlocal watch, peer
        if watch is not None:
            GLib.source_remove(watch)
            watch = None
        if peer:
            peer.close()
            peer = None
            print("Phone disconnected.")

    def drain(fd, condition):
        nonlocal watch
        try:
            if peer.recv(512):
                return True
        except BlockingIOError:
            return True
        except OSError:
            pass
        watch = None
        drop()
        return False

    def method(conn, sender, path, iface, name, params, inv):
        nonlocal peer, watch
        try:
            if sender != owner:
                raise PermissionError("Only BlueZ may use this profile")
            if name == "NewConnection":
                dev, index, _ = params.unpack()
                if not dev.endswith("/dev_" + PHONE.replace(":", "_")):
                    raise PermissionError("Only the selected phone may connect")
                fd = inv.get_message().get_unix_fd_list().get(index)
                drop()
                peer = socket.socket(
                    socket.AF_BLUETOOTH,
                    socket.SOCK_STREAM,
                    socket.BTPROTO_RFCOMM,
                    fileno=fd,
                )
                peer.setblocking(False)
                watch = GLib.io_add_watch(
                    fd,
                    GLib.PRIORITY_DEFAULT,
                    GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                    drain,
                )
                peer.sendall(b"DirtLENS - PHONE TEST OK | Waiting for HOLD\r\n")
                print("Phone connected. Take a new HOLD reading.")
            elif name == "RequestDisconnection":
                if params.unpack()[0].endswith("/dev_" + PHONE.replace(":", "_")):
                    drop()
            elif name == "Release":
                loop.quit()
            inv.return_value(None)
        except Exception as e:
            print("Connection failed:", e)
            inv.return_dbus_error("org.bluez.Error.Rejected", str(e))

    info = Gio.DBusNodeInfo.new_for_xml(XML)
    bus.register_object(PROFILE, info.interfaces[0], method, None, None)
    opts = {
        "Name": V("s", "DirtLENS"),
        "Role": V("s", "server"),
        "Channel": V("q", 7),
        "RequireAuthentication": V("b", True),
        "RequireAuthorization": V("b", False),
        "ServiceRecord": V("s", SDP),
    }
    call(
        "org.bluez",
        "/org/bluez",
        "org.bluez.ProfileManager1",
        "RegisterProfile",
        V("(osa{sv})", (PROFILE, UUID, opts)),
    )
    if not paired():
        print(
            "At the bluetoothctl prompt enter default-agent, pairable on, then discoverable on."
        )
        print(
            "Pair the phone with raspberrypi",
            PI,
            "and confirm matching codes. Then type exit.",
        )
        try:
            subprocess.run(["bluetoothctl", "--agent", "DisplayYesNo"], check=True)
        finally:
            for key in ("discoverable", "pairable"):
                subprocess.run(
                    ["bluetoothctl", key, "on" if adapter[key.title()] else "off"],
                    timeout=6,
                )
        if not paired():
            raise SystemExit(
                "Expected phone pairing not found. Check its Bluetooth address."
            )

    def send(data):
        if peer:
            try:
                peer.sendall(data)
                print("HOLD sent to phone.")
            except OSError as e:
                print("Send failed:", e)
                drop()
        else:
            print("HOLD skipped. Connect the app first.")
        return False

    log = subprocess.Popen(
        [
            "journalctl",
            "--no-pager",
            "-n",
            "0",
            "-f",
            "-u",
            "dirtlens.service",
            "-o",
            "json",
        ],
        stdout=subprocess.PIPE,
    )

    def follow():
        for line in log.stdout:
            try:
                data = reading(line)
                if data:
                    GLib.idle_add(send, data)
            except (ValueError, KeyError, TypeError):
                continue
        GLib.idle_add(loop.quit)

    threading.Thread(target=follow, daemon=True).start()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, loop.quit)
    print(
        "PHONE READY. Connect Serial Bluetooth Terminal to raspberrypi. Ctrl+C ends test."
    )
    try:
        loop.run()
    finally:
        drop()
        log.terminate()
        log.wait(timeout=4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pi", required=True)
    parser.add_argument("--phone", required=True)
    args = parser.parse_args()
    PI, PHONE = args.pi.upper(), args.phone.upper()
    main()
