import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

// The service only answers while another app is capturing. Closing the menu
// drops the texture and cancels the single outstanding request.
export class Preview extends PopupMenu.PopupBaseMenuItem {
    static {
        GObject.registerClass(this);
    }

    constructor(settings) {
        super({activate: false, can_focus: false});
        this._image = new St.Widget({
            style_class: 'tuxera-preview', reactive: true,
            x_expand: true, x_align: Clutter.ActorAlign.CENTER,
            accessible_name: 'Mirrored camera preview',
        });
        this.add_child(this._image);
        this._pan = new Clutter.PanGesture();
        this._pan.set_begin_threshold(0);
        this._pan.connect('recognize', () => {
            const point = this._pan.get_centroid();
            this._origin = [point.x, point.y, settings.get_double('pan-x'), settings.get_double('pan-y')];
            return Clutter.EVENT_STOP;
        });
        this._pan.connect('pan-update', () => {
            if (!this._origin)
                return;
            const point = this._pan.get_centroid();
            const [x, y, px, py] = this._origin;
            const distance = settings.get_double('zoom') - 1;
            if (distance <= 0 || settings.get_boolean('center-stage'))
                return;
            // Mirroring reverses horizontal movement only.
            const limit = v => Math.max(-1, Math.min(1, v));
            settings.set_double('pan-x', limit(px + 2 * (point.x - x) / this._image.width / distance));
            settings.set_double('pan-y', limit(py - 2 * (point.y - y) / this._image.height / distance));
        });
        this._image.add_action(this._pan);
        this.connect('destroy', () => this._stop());
    }

    sync(proxy, open, manual) {
        this._pan.enabled = manual;
        if (!open || !proxy) {
            this._stop();
            this.visible = false;
        } else if (!this._cancel) {
            this.visible = true;
            this._cancel = new Gio.Cancellable();
            this._next(proxy, this._cancel);
        }
    }

    _next(proxy, cancel) {
        proxy.call('Preview', null, Gio.DBusCallFlags.NO_AUTO_START, 1500, cancel, (source, res) => {
            if (cancel.is_cancelled())
                return;
            try {
                const bytes = source.call_finish(res).get_child_value(0).get_data_as_bytes();
                if (bytes.get_size() === 320 * 180 * 3) {
                    const content = St.ImageContent.new_with_preferred_size(320, 180);
                    content.set_bytes(global.stage.context.get_backend().get_cogl_context(),
                        bytes, Cogl.PixelFormat.RGB_888, 320, 180, 960);
                    this._image.content = content;
                }
            } catch (error) {
                this._image.content = null;
                if (!error.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.TIMED_OUT)) {
                    console.warn('Tuxera preview unavailable', error);
                    this.visible = false;
                    return;
                }
            }
            this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 65, () => {
                this._timer = 0;
                this._next(proxy, cancel);
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    _stop() {
        if (!this._cancel)
            return;
        this._cancel.cancel();
        this._cancel = null;
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        this._image.content = null;
    }
}
