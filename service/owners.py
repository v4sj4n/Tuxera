"""The D-Bus side: tells the desktop who uses the camera, and gives KDE access to the settings."""

import base64
import json
import os
import subprocess
import threading
from pathlib import Path

from gi.repository import Gio, GLib

PATH = "/com/vasjan/Tuxera"
INTERFACE = "com.vasjan.Tuxera"
# Only the panel that shows the controls may see preview frames.
SHELLS = ("org.gnome.Shell", "org.kde.plasmashell")
PROPERTIES = "org.freedesktop.DBus.Properties"
INFO = Gio.DBusNodeInfo.new_for_xml(f"""
<node><interface name="{INTERFACE}">
    <property name="CameraPids" type="au" access="read"/>
    <property name="AmbientLux" type="d" access="read"/>
    <property name="DimRoom" type="b" access="read"/>
    <property name="Streaming" type="b" access="read"/>
    <property name="State" type="s" access="read"/>
    <method name="Preview"><arg type="ay" direction="out"/></method>
    <method name="PreviewImage"><arg type="s" direction="out"/></method>
    <method name="Set"><arg name="key" type="s"/><arg name="json" type="s"/></method>
    <method name="Recenter"/>
</interface></node>
""")


def app_processes(pid):
    """A browser opens the stream in a helper, but its window belongs to the parent."""
    while pid > 1:
        yield pid
        try:
            proc = Path(f"/proc/{pid}")
            parent = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[1])
            base = Path(f"/proc/{parent}")
            # Stop at the app boundary. In particular never include the shell
            # or a terminal which happened to launch the client.
            scope = (proc / "cgroup").read_text().strip()
            is_app = "/app-" in scope and scope.endswith((".scope", ".service"))
            same_app = is_app and scope == (base / "cgroup").read_text().strip()
            if not same_app and not (proc / "exe").samefile(base / "exe"):
                break
            pid = parent
        except (OSError, ValueError, IndexError):
            break


def device_readers():
    # Called once on STREAMON, never on a timer or from the frame callback.
    try:
        result = subprocess.run(["fuser", "/dev/video42"], capture_output=True, timeout=1)
        return {int(p) for p in result.stdout.split() if p.isdigit()} - {os.getpid()}
    except (OSError, subprocess.TimeoutExpired):
        return set()


def read_lux():
    for sensor in Path("/sys/bus/iio/devices").glob("iio:device*/in_illuminance_input"):
        try:
            lux = float(sensor.read_text())
            if lux >= 0:
                return lux
        except (OSError, ValueError):
            continue
    return None


def dim_room(lux=None, previous=None):
    if lux is None:
        lux = read_lux()
    # A wide gap and slow samples prevent the border from toggling itself.
    threshold = 60 if previous is None else (95 if previous else 45)
    return lux is not None and lux < threshold


class Owners:
    def __init__(self, settings):
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self._settings = settings
        self._keys = settings.get_property("settings-schema").list_keys()
        settings.connect("changed", lambda *_: self._change())
        self._properties = {
            "CameraPids": GLib.Variant("au", []),
            "DimRoom": GLib.Variant("b", False),
            "AmbientLux": GLib.Variant("d", -1),
            "Streaming": GLib.Variant("b", False),
        }
        self._ambient_timer = 0
        self._streams = set()
        self._device = set()
        self._shells = {}
        self._lock = threading.Lock()
        self._preview = None
        self.recenter = threading.Event()
        self._bus.register_object(PATH, INFO.interfaces[0], self._call, self._get, None)
        for name in SHELLS:
            Gio.bus_watch_name_on_connection(
                self._bus, name, Gio.BusNameWatcherFlags.NONE, self._on_shell, self._on_shell
            )

    def _on_shell(self, _bus, name, owner=None):
        self._shells[name] = owner

    def _state(self):
        """Everything above and the settings as JSON, because QML does not decode nested D-Bus types."""
        state = {key: value.unpack() for key, value in self._properties.items()}
        state["Settings"] = {key: self._settings.get_value(key).unpack() for key in self._keys}
        return GLib.Variant("s", json.dumps(state))

    def _set(self, key, text):
        """QML has no access to GSettings and writes through here. Returns whether the value fits."""
        try:
            value = json.loads(text)
        except ValueError:
            return False
        if key not in self._keys:
            return False
        kind = self._settings.get_value(key).get_type_string()
        if isinstance(value, bool) != (kind == "b") or not isinstance(value, (bool, int, float)):
            return False
        value = GLib.Variant(kind, value)
        schema = self._settings.get_property("settings-schema").get_key(key)
        return schema.range_check(value) and self._settings.set_value(key, value)

    def _get(self, _bus, _sender, _path, _interface, key):
        return self._state() if key == "State" else self._properties[key]

    def _change(self, **updates):
        self._properties.update(updates)
        updates["State"] = self._state()
        self._bus.emit_signal(
            None, PATH, PROPERTIES, "PropertiesChanged", GLib.Variant("(sa{sv}as)", (INTERFACE, updates, []))
        )

    def _call(self, _bus, sender, _path, _interface, method, args, invocation):
        if method == "Set":
            key = args.get_child_value(0).get_string()
            if self._set(key, args.get_child_value(1).get_string()):
                invocation.return_value(None)
            else:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", f"Bad value for {key}")
            return
        if sender not in self._shells.values():
            invocation.return_dbus_error("org.freedesktop.DBus.Error.AccessDenied", "Shell only")
            return
        if method == "Recenter":
            if self._properties["Streaming"].unpack():
                self.recenter.set()
            invocation.return_value(None)
            return
        with self._lock:
            if self._properties["Streaming"].unpack() and self._preview is None:
                self._preview = invocation
                return
        self._answer(invocation)

    @staticmethod
    def _answer(request, image=None):
        """Raw RGB for GNOME, which makes textures from it, or a data URL for QML. Empty without an image."""
        import cv2

        if request.get_method_name() == "PreviewImage":
            url = ""
            if image is not None:
                _, jpeg = cv2.imencode(".jpg", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
                url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
            request.return_value(GLib.Variant("(s)", (url,)))
        else:
            data = GLib.Bytes.new(b"" if image is None else image.tobytes())
            pixels = GLib.Variant.new_from_bytes(GLib.VariantType.new("ay"), data, True)
            request.return_value(GLib.Variant.new_tuple(pixels))

    def streaming(self, active):
        if active == self._properties["Streaming"].unpack():
            return
        self._change(Streaming=GLib.Variant("b", active))
        if not active:
            self.recenter.clear()
            with self._lock:
                if self._preview:
                    self._answer(self._preview)
                    self._preview = None

    def preview(self, y, uv):
        # At most one unicast reply per Shell request. No stored video,
        # independent camera session or scaling work while the menu is closed.
        if self._preview is None:
            return
        with self._lock:
            request, self._preview = self._preview, None
        if request is None:
            return
        import cv2

        image = cv2.cvtColorTwoPlane(cv2.resize(y, (320, 180)), cv2.resize(uv, (160, 90)), cv2.COLOR_YUV2RGB_NV12)
        self._answer(request, cv2.flip(image, 1))

    def streams_changed(self, pids):
        if pids != self._streams:
            self._streams = pids
            self._publish()

    def device_changed(self, active):
        self._device = device_readers() if active else set()
        self._publish()

    def _publish(self):
        pids = {p for pid in self._streams | self._device for p in app_processes(pid)}
        updates = {"CameraPids": GLib.Variant("au", sorted(pids))}
        if pids and not self._ambient_timer:
            self._sample_ambient(initial=True)
            self._ambient_timer = GLib.timeout_add_seconds(5, self._sample_ambient)
        elif not pids and self._ambient_timer:
            GLib.source_remove(self._ambient_timer)
            self._ambient_timer = 0
        self._change(**updates)

    def _sample_ambient(self, initial=False):
        lux = read_lux()
        before = self._properties["AmbientLux"].unpack()
        dim = self._properties["DimRoom"].unpack()
        if lux is None:
            if initial:
                self._change(AmbientLux=GLib.Variant("d", -1), DimRoom=GLib.Variant("b", False))
            return GLib.SOURCE_CONTINUE
        first = initial or before < 0
        filtered = lux if first else 0.65 * before + 0.35 * lux
        low = dim_room(filtered, None if first else dim)
        if first or abs(filtered - before) >= 0.5 or dim != low:
            self._change(AmbientLux=GLib.Variant("d", filtered), DimRoom=GLib.Variant("b", low))
        return GLib.SOURCE_CONTINUE


class CameraGraph:
    """Merge pw-dump monitor deltas. A running camera alone doesn't identify its user."""

    def __init__(self):
        self.nodes = {}
        self.clients = {}
        self.links = {}

    def update(self, objects):
        for item in objects:
            key, info = item["id"], item.get("info")
            if info is None:
                for table in (self.nodes, self.clients, self.links):
                    table.pop(key, None)
                continue
            kind = item.get("type", "").split(":")[-1]
            if kind == "Link":
                link = self.links.setdefault(key, {})
                for field in ("output-node-id", "input-node-id", "state"):
                    if field in info:
                        link[field] = info[field]
            elif kind in ("Node", "Client"):
                table = self.nodes if kind == "Node" else self.clients
                entry = table.setdefault(key, {})
                entry.update(info.get("props") or {})
                if "state" in info:
                    entry["state"] = info["state"]

    def consumers(self):
        result = set()
        for link in self.links.values():
            if link.get("state") != "active":
                continue
            source = self.nodes.get(link.get("output-node-id"), {})
            sink = self.nodes.get(link.get("input-node-id"), {})
            if source.get("media.class") != "Video/Source" or sink.get("media.class") != "Stream/Input/Video":
                continue
            if source.get("media.role") in ("Screen", "ScreenCast"):
                continue
            if sink.get("node.name") == "aurora_camera_denoise.input":
                continue
            client = self.clients.get(sink.get("client.id"), {})
            # The security PID can be the desktop portal. The application PID
            # identifies the actual browser capture process in that case.
            pid = client.get("application.process.id") or client.get("pipewire.sec.pid")
            if str(pid).isdigit() and 1 < int(pid) < 2**31 and int(pid) != os.getpid():
                result.add(int(pid))
        return result
