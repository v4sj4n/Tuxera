// The mirrored picture apps get, on request from the service. Never starts the camera.

import QtQuick
import org.kde.kirigami as Kirigami

Item {
    id: preview

    required property var tuxera
    required property bool panning
    readonly property bool live: tuxera.expanded && tuxera.streaming && Window.window?.visible === true
    property bool waiting: false

    visible: tuxera.streaming
    implicitHeight: width * 9 / 16

    function next() {
        if (!live || waiting)
            return;
        waiting = true;
        tuxera.call("PreviewImage", [], reply => {
            waiting = false;
            image.source = live ? reply : "";
            pause.start();
        });
    }

    onLiveChanged: {
        if (live)
            next();
        else
            image.source = "";
    }
    Component.onCompleted: next()

    Timer {
        id: pause
        interval: 65
        onTriggered: preview.next()
    }

    Kirigami.ShadowedRectangle {
        anchors.fill: parent
        color: "black"
        radius: Kirigami.Units.cornerRadius
    }

    Image {
        id: image
        anchors.fill: parent
        cache: false
        retainWhileLoading: true
        Accessible.name: "Mirrored camera preview"
    }

    DragHandler {
        id: drag

        property real startX: 0
        property real startY: 0

        target: null
        enabled: preview.panning
        cursorShape: Qt.SizeAllCursor
        onActiveChanged: {
            if (active) {
                startX = preview.tuxera.value("pan-x");
                startY = preview.tuxera.value("pan-y");
            }
        }
        onActiveTranslationChanged: {
            if (!active)
                return;
            // Mirroring reverses horizontal movement only.
            const distance = preview.tuxera.value("zoom") - 1;
            const limit = v => Math.max(-1, Math.min(1, v));
            preview.tuxera.set("pan-x", limit(startX + 2 * activeTranslation.x / preview.width / distance));
            preview.tuxera.set("pan-y", limit(startY - 2 * activeTranslation.y / preview.height / distance));
        }
    }
}
