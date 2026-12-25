// The Tuxera controls for the Plasma system tray. Settings live in the camera service.

import QtQuick
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: root

    readonly property var service: watcher.registered && tuxera.properties.State ? JSON.parse(tuxera.properties.State) : null
    readonly property bool running: service !== null
    readonly property bool streaming: service?.Streaming ?? false
    readonly property bool on: value("enabled") ?? false

    readonly property string status: {
        if (!running)
            return "Camera service offline";
        if (!on)
            return "Off. Apps get the plain camera";
        const active = [["center-stage", "Center Stage"], ["portrait", "Portrait"],
            ["studio-light", "Studio Light"], ["edge-light", "Edge Light"]]
            .filter(([key]) => value(key)).map(([_key, title]) => title);
        return active.join(", ") || "No effects";
    }

    function value(key) {
        return service?.Settings?.[key];
    }

    function call(member, args, done) {
        DBus.SessionBus.asyncCall({
            service: "com.vasjan.Tuxera", path: "/com/vasjan/Tuxera", iface: "com.vasjan.Tuxera",
            member, arguments: args,
        }, reply => done(String(reply.value ?? "")), error => {
            console.warn("Tuxera:", member, error?.error?.message ?? error);
            if (member !== "Set")
                done("");
        });
    }

    function set(key, value) {
        call("Set", [key, JSON.stringify(value)], () => {});
    }

    Plasmoid.icon: on ? "camera-web-symbolic" : "camera-off-symbolic"
    // Shows up next to the clock during a call and stays in the tray's popup otherwise.
    Plasmoid.status: streaming ? PlasmaCore.Types.ActiveStatus : PlasmaCore.Types.PassiveStatus
    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: "Turn On Tuxera"
            icon.name: "camera-web-symbolic"
            checkable: true
            checked: root.on
            enabled: root.running
            onTriggered: root.set("enabled", !root.on)
        }
    ]
    toolTipMainText: "Tuxera"
    toolTipSubText: status

    fullRepresentation: Controls {
        tuxera: root
    }

    DBus.DBusServiceWatcher {
        id: watcher
        busType: DBus.BusType.Session
        watchedService: "com.vasjan.Tuxera"
        onRegisteredChanged: if (registered) tuxera.updateAll()
    }

    DBus.Properties {
        id: tuxera
        busType: DBus.BusType.Session
        service: "com.vasjan.Tuxera"
        path: "/com/vasjan/Tuxera"
        iface: "com.vasjan.Tuxera"
    }
}
