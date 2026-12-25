import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import org.kde.plasma.extras as PlasmaExtras

PlasmaExtras.Representation {
    id: controls

    required property var tuxera
    readonly property bool tracking: tuxera.value("center-stage") ?? false
    readonly property bool panning: tuxera.on && !tracking && (tuxera.value("zoom") ?? 1) > 1.001

    Layout.minimumWidth: Kirigami.Units.gridUnit * 20
    Layout.minimumHeight: Kirigami.Units.gridUnit * 20
    Layout.preferredWidth: Kirigami.Units.gridUnit * 22
    Layout.preferredHeight: Kirigami.Units.gridUnit * 30
    collapseMarginsHint: true

    component Toggle: PlasmaComponents.Switch {
        required property string key

        Layout.fillWidth: true
        checked: controls.tuxera.value(key) ?? false
        onToggled: controls.tuxera.set(key, checked)
    }

    component Level: RowLayout {
        id: level

        required property string key
        required property string label
        property real from: 0
        readonly property bool zoom: key.endsWith("zoom")
        readonly property real value: controls.tuxera.value(key) ?? from

        Layout.leftMargin: Kirigami.Units.gridUnit
        spacing: Kirigami.Units.smallSpacing

        PlasmaComponents.Label {
            Layout.preferredWidth: Kirigami.Units.gridUnit * 5
            text: level.label
        }
        PlasmaComponents.Slider {
            id: slider
            Layout.fillWidth: true
            from: level.from
            to: level.zoom ? 3 : 1
            Accessible.name: level.label
            onMoved: controls.tuxera.set(level.key, value)

            // Leave the handle alone while it is dragged.
            Binding on value {
                when: !slider.pressed
                value: level.value
                restoreMode: Binding.RestoreNone
            }
        }
        PlasmaComponents.Label {
            Layout.preferredWidth: Kirigami.Units.gridUnit * 2.5
            horizontalAlignment: Text.AlignRight
            text: level.zoom ? `${slider.value.toFixed(2)}×` : `${Math.round(slider.value * 100)}%`
        }
    }

    header: PlasmaExtras.PlasmoidHeading {
        ColumnLayout {
            anchors.fill: parent

            RowLayout {
                Toggle {
                    key: "enabled"
                    text: "Tuxera"
                    enabled: controls.tuxera.running
                }
            }
            PlasmaComponents.TabBar {
                id: tabs
                Layout.fillWidth: true
                PlasmaComponents.TabButton { text: "Camera" }
                PlasmaComponents.TabButton { text: "Picture" }
            }
        }
    }

    PlasmaComponents.ScrollView {
        id: scroll
        anchors.fill: parent
        contentWidth: availableWidth

        ColumnLayout {
            width: scroll.availableWidth
            spacing: Kirigami.Units.smallSpacing

            Preview {
                tuxera: controls.tuxera
                panning: controls.panning
                Layout.preferredWidth: Kirigami.Units.gridUnit * 16
                Layout.alignment: Qt.AlignHCenter
                Layout.margins: Kirigami.Units.largeSpacing
            }

            PlasmaComponents.Label {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.largeSpacing
                visible: !controls.tuxera.running || !controls.tuxera.on || !controls.tuxera.streaming
                wrapMode: Text.WordWrap
                opacity: 0.7
                text: !controls.tuxera.running || !controls.tuxera.on
                    ? controls.tuxera.status : "Choose Tuxera as the camera in your app."
            }

            ColumnLayout {
                visible: tabs.currentIndex === 0 && controls.tuxera.on
                Layout.margins: Kirigami.Units.largeSpacing
                spacing: Kirigami.Units.smallSpacing

                Toggle { id: centerStage; key: "center-stage"; text: "Center Stage" }
                Level { key: "tracking-zoom"; label: "Zoom"; from: 1.05; visible: controls.tracking }
                Level { key: "zoom"; label: "Zoom"; from: 1; visible: !controls.tracking }
                RowLayout {
                    visible: controls.panning
                    Layout.leftMargin: Kirigami.Units.gridUnit
                    PlasmaComponents.Label {
                        Layout.fillWidth: true
                        text: "Drag the preview to pan"
                        opacity: 0.7
                    }
                    PlasmaComponents.Button {
                        text: "Recenter"
                        enabled: controls.tuxera.streaming
                        onClicked: controls.tuxera.call("Recenter", [], () => {})
                    }
                    PlasmaComponents.Button {
                        text: "Reset"
                        onClicked: {
                            controls.tuxera.set("zoom", 1);
                            controls.tuxera.set("pan-x", 0);
                            controls.tuxera.set("pan-y", 0);
                        }
                    }
                }
                Toggle { id: portrait; key: "portrait"; text: "Portrait" }
                Level { key: "portrait-strength"; label: "Blur"; visible: portrait.checked }
                Toggle { id: studio; key: "studio-light"; text: "Studio Light" }
                Level { key: "studio-light-strength"; label: "Intensity"; visible: studio.checked }
                Toggle { id: edge; key: "edge-light"; text: "Edge Light" }
                Level { key: "edge-light-brightness"; label: "Brightness"; visible: edge.checked }
                Level { key: "edge-light-width"; label: "Width"; visible: edge.checked }
                Level { key: "edge-light-warmth"; label: "Warmth"; visible: edge.checked }
                Toggle { key: "edge-light-dim-only"; text: "Automatic in Low Light"; visible: edge.checked; Layout.leftMargin: Kirigami.Units.gridUnit }
                Toggle { key: "edge-light-adaptive"; text: "Adaptive Edge Light"; visible: edge.checked; Layout.leftMargin: Kirigami.Units.gridUnit }
            }

            ColumnLayout {
                visible: tabs.currentIndex === 1 && controls.tuxera.running
                Layout.margins: Kirigami.Units.largeSpacing
                spacing: Kirigami.Units.smallSpacing

                Level { key: "sharpness"; label: "Sharpness"; Layout.leftMargin: 0; visible: controls.tuxera.on }
                Toggle { key: "low-light"; text: "Low Light"; visible: controls.tuxera.on }
                Toggle { key: "white-balance"; text: "Auto White Balance"; visible: controls.tuxera.on }
                Toggle { key: "full-hd"; text: "Full HD"; enabled: !saver.checked }
                Toggle { id: saver; key: "battery-saver"; text: "Battery Saver" }
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    opacity: 0.7
                    text: "Resolution changes take effect after every app closes the camera."
                }
            }
        }
    }
}
