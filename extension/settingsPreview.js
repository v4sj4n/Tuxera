import Adw from 'gi://Adw?version=1';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gst from 'gi://Gst?version=1.0';
import GstApp from 'gi://GstApp?version=1.0';
import Gtk from 'gi://Gtk?version=4.0';

const WIDTH = 384;
const HEIGHT = 216;
const SERVICE = 'com.vasjan.Tuxera';

// One ordinary PipeWire reader for the entire settings window. This keeps
// the Shell-only D-Bus preview private and never falls back to a raw camera.
export class SettingsPreview {
    constructor(window) {
        this._views = [];
        this._window = window;
        this._timer = 0;
        this._pipeline = null;
        window.connect('map', () => this._checkStream());
        window.connect('unmap', () => this.stop());
    }

    addTo(page) {
        const group = new Adw.PreferencesGroup();
        const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, spacing: 8});
        const picture = new Gtk.Picture({
            visible: false, canShrink: true, contentFit: Gtk.ContentFit.CONTAIN,
            halign: Gtk.Align.CENTER, widthRequest: 288, heightRequest: 162,
            alternativeText: 'Mirrored Tuxera camera preview',
        });
        picture.add_css_class('card');
        const row = new Gtk.Box({spacing: 8});
        const label = new Gtk.Label({label: 'Camera preview', xalign: 0, hexpand: true, wrap: true});
        const button = new Gtk.Button({label: 'Start Preview', valign: Gtk.Align.CENTER});
        button.connect('clicked', () => this._pipeline ? this.stop() : this.start());
        row.append(label);
        row.append(button);
        box.append(picture);
        box.append(row);
        group.add(box);
        page.add(group);
        this._views.push({picture, button, label});
    }

    _checkStream() {
        // An idle camera needs an explicit click. Joining an existing call
        // automatically provides immediate feedback when adjusting effects.
        this._check = new Gio.Cancellable();
        const check = this._check;
        Gio.DBus.session.call(SERVICE, '/com/vasjan/Tuxera',
            'org.freedesktop.DBus.Properties', 'Get',
            new GLib.Variant('(ss)', [SERVICE, 'Streaming']), null,
            Gio.DBusCallFlags.NO_AUTO_START, 1000, check, (bus, result) => {
                if (check.is_cancelled())
                    return;
                try {
                    if (bus.call_finish(result).deepUnpack()[0].unpack() && this._window.get_mapped())
                        this.start();
                } catch {
                    // Leave the explicit start button available when offline.
                }
            });
    }

    start() {
        if (this._pipeline)
            return;
        this._check?.cancel();
        try {
            Gst.init(null);
            this._pipeline = Gst.parse_launch(
                'pipewiresrc target-object=tuxera_camera ' +
                'stream-properties=props,media.class=Stream/Input/Video,media.role=Camera,node.dont-fallback=true ' +
                '! videorate drop-only=true ! video/x-raw,framerate=12/1 ' +
                '! videoscale ! video/x-raw,width=384,height=216 ' +
                '! videoflip method=horizontal-flip ! videoconvert ! video/x-raw,format=RGB ' +
                '! appsink name=preview sync=false max-buffers=1 drop=true');
            this._sink = this._pipeline.get_by_name('preview');
            if (!(this._sink instanceof GstApp.AppSink) ||
                this._pipeline.set_state(Gst.State.PLAYING) === Gst.StateChangeReturn.FAILURE)
                throw new Error('Camera stream unavailable');
            for (const {button, label} of this._views) {
                button.label = 'Stop Preview';
                label.label = 'Starting camera…';
            }
            this._last = GLib.get_monotonic_time();
            this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 80, () => {
                try {
                    this._refresh();
                    return GLib.SOURCE_CONTINUE;
                } catch (error) {
                    console.warn('Tuxera settings preview', error);
                    this._timer = 0;
                    this.stop('Preview unavailable');
                    return GLib.SOURCE_REMOVE;
                }
            });
        } catch (error) {
            console.warn('Tuxera settings preview', error);
            this.stop('Preview unavailable');
        }
    }

    _refresh() {
        const message = this._pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS);
        if (message || GLib.get_monotonic_time() - this._last > 7000000)
            throw new Error('Tuxera is not sending video');
        const sample = this._sink.try_pull_sample(0);
        if (!sample)
            return;
        const buffer = sample.get_buffer();
        const bytes = GLib.Bytes.new(buffer.extract_dup(0, WIDTH * HEIGHT * 3));
        const texture = Gdk.MemoryTexture.new(WIDTH, HEIGHT, Gdk.MemoryFormat.R8G8B8, bytes, WIDTH * 3);
        for (const {picture, label} of this._views) {
            picture.paintable = texture;
            picture.visible = true;
            label.label = 'Mirrored preview';
        }
        this._last = GLib.get_monotonic_time();
    }

    stop(status = 'Camera preview') {
        this._check?.cancel();
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        this._pipeline?.set_state(Gst.State.NULL);
        this._pipeline = this._sink = null;
        for (const {picture, button, label} of this._views) {
            picture.paintable = null;
            picture.visible = false;
            label.label = status;
            button.label = 'Start Preview';
        }
    }
}
