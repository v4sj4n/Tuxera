// Edge Light for KDE Plasma. Runs inside KWin, which knows the active window and the pointer.

import QtQuick
import QtQuick as Quick  // KWin has its own Window
import org.kde.kwin
import org.kde.plasma.workspace.dbus as DBus
import "pages.mjs" as Pages

Item {
    id: root

    readonly property int inset: 8
    readonly property int minWidth: 16
    readonly property int maxWidth: 130
    readonly property real glow: 1.3
    readonly property int pointerRadius: 190

    readonly property var service: watcher.registered && tuxera.properties.State ? JSON.parse(tuxera.properties.State) : null
    readonly property var settings: service?.Settings ?? null
    readonly property bool wanted: (settings?.["enabled"] && settings?.["edge-light"]) ?? false
    readonly property bool darkEnough: !settings?.["edge-light-dim-only"] || service?.DimRoom === true
    property bool cameraInView: false
    readonly property bool lit: wanted && darkEnough && cameraInView

    // The look, matching the GNOME version.
    readonly property real lux: service?.AmbientLux ?? -1
    readonly property bool adaptive: (settings?.["edge-light-adaptive"] ?? false) && lux >= 0
    readonly property real dark: 1 / (1 + Math.max(0, lux) / 50)
    readonly property real brightness: (settings?.["edge-light-brightness"] ?? 0.9) * (adaptive ? 0.3 + 0.7 * dark : 1)
    readonly property real warmth: Math.min(1, (settings?.["edge-light-warmth"] ?? 0.5) + (adaptive ? 0.22 * dark : 0))
    readonly property real band: minWidth + (maxWidth - minWidth) * (settings?.["edge-light-width"] ?? 0.4) * brightness
    readonly property int reach: Math.ceil(inset + band * (1 + glow))
    readonly property color cool: Qt.rgba(0.80, 0.90, 1.0, 1)
    readonly property color neutral: Qt.rgba(1.0, 0.98, 0.95, 1)
    readonly property color warm: Qt.rgba(1.0, 0.76, 0.48, 1)
    readonly property color tint: warmth < 0.5 ? mix(cool, neutral, warmth * 2) : mix(neutral, warm, warmth * 2 - 1)

    // The laptop's own screen, below its camera. Otherwise the primary one.
    readonly property var screen: Workspace.screens.find(s => /^(eDP|LVDS|DSI)/.test(s.name)) ?? Workspace.screenOrder[0]
    readonly property rect area: screen?.geometry ?? Qt.rect(0, 0, 0, 0)
    // Top, bottom, left and right, relative to the screen.
    readonly property var strips: [
        Qt.rect(0, 0, area.width, reach),
        Qt.rect(0, area.height - reach, area.width, reach),
        Qt.rect(0, reach, reach, area.height - 2 * reach),
        Qt.rect(area.width - reach, reach, reach, area.height - 2 * reach),
    ]

    // The active window, or the last one while a panel popup like the Tuxera widget is open.
    property var window: null
    // What each camera app showed when its stream began: pid → {window, title}.
    property var pages: ({})

    function mix(from, to, t) {
        return Qt.rgba(from.r + (to.r - from.r) * t, from.g + (to.g - from.g) * t, from.b + (to.b - from.b) * t, 1);
    }

    function refresh() {
        const clients = service?.CameraPids ?? [];
        for (const pid in pages) {
            // Switching the light off and on picks the call's page again.
            if (!wanted || !clients.includes(Number(pid)))
                delete pages[pid];
        }
        const active = Workspace.activeWindow;
        if (!active?.resourceClass.endsWith("plasmashell") || active.desktopWindow)
            window = active;
        if (!wanted || !window || !clients.includes(window.pid)) {
            cameraInView = false;
            return;
        }
        if (!pages[window.pid])
            pages[window.pid] = {window, title: window.caption};
        const page = pages[window.pid];
        cameraInView = page.window === window && Pages.samePage(page.title, window.caption, window.resourceClass);
    }

    onWantedChanged: refresh()
    onServiceChanged: refresh()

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

    Connections {
        target: Workspace
        function onWindowActivated() {
            root.refresh();
        }
        function onWindowRemoved(removed) {
            for (const pid in root.pages) {
                if (root.pages[pid].window === removed)
                    delete root.pages[pid];
            }
            if (root.window === removed) {
                root.window = null;
                root.refresh();
            }
        }
        function onWindowAdded(window) {
            // Whoever watches the screen, shared or recorded, should not see the light.
            if (window.caption === "Tuxera Edge Light")
                window.excludeFromCapture = true;
        }
    }

    Connections {
        target: root.window
        function onCaptionChanged() {
            root.refresh();
        }
    }

    // Four strips instead of one large window: the middle of the screen costs nothing.
    component Strip: Quick.Window {
        id: strip

        required property int index
        readonly property rect part: root.strips[index]

        title: "Tuxera Edge Light"
        flags: Qt.FramelessWindowHint | Qt.BypassWindowManagerHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        color: "transparent"
        visible: effect.opacity > 0 && part.width > 0 && part.height > 0
        x: root.area.x + part.x
        y: root.area.y + part.y
        width: part.width
        height: part.height

        ShaderEffect {
            id: effect

            readonly property real level: 0.76 + 0.24 * root.brightness
            readonly property real band: root.band
            readonly property real reach: root.reach
            readonly property size size: Qt.size(root.area.width, root.area.height)
            readonly property vector4d place: Qt.vector4d(strip.part.x, strip.part.y, strip.part.width, strip.part.height)
            readonly property color tint: root.tint
            // Stays the same while the pointer is elsewhere, so the strip is not drawn again.
            readonly property point pointer: {
                const far = Qt.point(-10000, -10000);
                if (!strip.visible)
                    return far;
                const x = Workspace.cursorPos.x - root.area.x;
                const y = Workspace.cursorPos.y - root.area.y;
                const r = root.pointerRadius;
                const p = strip.part;
                const near = x > p.x - r && x < p.x + p.width + r && y > p.y - r && y < p.y + p.height + r;
                return near ? Qt.point(x, y) : far;
            }

            anchors.fill: parent
            fragmentShader: "edgelight.frag.qsb"
            opacity: root.lit ? 1 : 0

            Behavior on opacity {
                NumberAnimation { duration: 180; easing.type: Easing.OutQuad }
            }
        }
    }

    // Windows inside an Item would wait for that Item to get a window of its own.
    Instantiator {
        model: root.strips.length
        delegate: Strip {}
    }
}
