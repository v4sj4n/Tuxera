import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GObject from 'gi://GObject';
import Mtk from 'gi://Mtk';
import Gio from 'gi://Gio';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {samePage} from './pages.mjs';

const FADE_MS = 180;
const INSET = 8;
const MIN_WIDTH = 16;
const MAX_WIDTH = 130;
// How far the glow reaches past the band, as a multiple of the band's width.
const GLOW = 1.3;
// The light is gone within the first radius of the pointer and full again at the second.
const POINTER_INNER = 40;
const POINTER_OUTER = 190;

const DECLARATIONS = `
uniform vec2 size;
uniform vec2 pointer;
uniform vec3 color;
uniform float level;
uniform float band;
uniform float reach;

float rounded_box(vec2 p, vec2 half_size, float radius) {
    vec2 q = abs(p) - half_size + radius;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
}
`;

// Premultiplied alpha. The distance is measured from the middle line of the band.
const CODE = `
vec2 p = cogl_tex_coord0_in.xy * size;
float middle = ${INSET.toFixed(1)} + band * 0.5;
float d = abs(rounded_box(p - size * 0.5, size * 0.5 - middle, 26.0 + band * 0.5)) - band * 0.5;
float core = 1.0 - smoothstep(-0.3 * band, 1.5, d);
float glow = 0.4 * exp(-max(d, 0.0) / (0.32 * band));
float edge = min(min(p.x, p.y), min(size.x - p.x, size.y - p.y));
float light = max(core, glow) * (1.0 - smoothstep(reach * 0.75, reach, edge));
light *= smoothstep(${POINTER_INNER.toFixed(1)}, ${POINTER_OUTER.toFixed(1)}, distance(p, pointer));
float noise = fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453) - 0.5;
float a = clamp(light * level + noise / 255.0 * step(0.004, light), 0.0, 1.0);
cogl_color_out = vec4(color * a, a);
`;

const COOL = [0.80, 0.90, 1.0];
const WHITE = [1.0, 0.98, 0.95];
const WARM = [1.0, 0.76, 0.48];

function mix(from, to, t) {
    return from.map((v, i) => v + (to[i] - v) * t);
}

// A frame of light around one monitor. It paints only four strips along the edges, so the
// middle of the screen costs nothing. It is not reactive: input goes to what is below.
const Frame = GObject.registerClass(
class TuxeraEdgeLightFrame extends St.Widget {
    _init() {
        super._init({reactive: false, visible: false, opacity: 0});
        const context = global.stage.context.get_backend().get_cogl_context();
        this._pipeline = Cogl.Pipeline.new(context);
        // Without a layer the shader gets no texture coordinates.
        this._pipeline.set_layer_null_texture(0);
        // Cogl cannot tell that the snippet is translucent and would paint without blending.
        this._pipeline.set_blend('RGBA = ADD (SRC_COLOR, DST_COLOR * (1 - SRC_COLOR[A]))');
        const light = Cogl.Snippet.new(Cogl.SnippetHook.FRAGMENT, DECLARATIONS, null);
        light.set_replace(CODE);
        this._pipeline.add_snippet(light);
        this._pointer = [-1e4, -1e4];
        this.setLook(1, 0.5, 0.5);
    }

    setLook(brightness, width, warmth) {
        this._level = 0.76 + 0.24 * brightness;
        this._band = MIN_WIDTH + (MAX_WIDTH - MIN_WIDTH) * width * brightness;
        this._reach = Math.ceil(INSET + this._band * (1 + GLOW));
        this._color = warmth < 0.5
            ? mix(COOL, WHITE, warmth * 2)
            : mix(WHITE, WARM, warmth * 2 - 1);
        this.queue_redraw();
    }

    // Stage coordinates. Only the parts of the light the pointer left and entered repaint.
    movePointer(x, y) {
        const [oldX, oldY] = this._pointer;
        this._pointer = [x - this.x, y - this.y];
        this._redrawAround(oldX, oldY);
        this._redrawAround(...this._pointer);
    }

    _redrawAround(x, y) {
        const r = POINTER_OUTER;
        const deep = this._reach + r;
        if (x < -r || y < -r || x > this.width + r || y > this.height + r ||
            (x > deep && y > deep && x < this.width - deep && y < this.height - deep))
            return;
        this.queue_redraw_with_clip(new Mtk.Rectangle({
            x: Math.floor(x - r), y: Math.floor(y - r), width: 2 * r + 2, height: 2 * r + 2,
        }));
    }

    _uniform(name, values) {
        this._pipeline.set_uniform_float(
            this._pipeline.get_uniform_location(name), values.length, 1, values);
    }

    vfunc_paint_node(root) {
        const [w, h] = [this.width, this.height];
        this._uniform('size', [w, h]);
        this._uniform('pointer', this._pointer);
        this._uniform('color', this._color);
        this._uniform('level', [this._level * this.get_paint_opacity() / 255]);
        this._uniform('band', [this._band]);
        this._uniform('reach', [this._reach]);

        const node = Clutter.PipelineNode.new(this._pipeline);
        const r = Math.min(this._reach, w / 2, h / 2);
        for (const [x1, y1, x2, y2] of [
            [0, 0, w, r],
            [0, h - r, w, h],
            [0, r, r, h - r],
            [w - r, r, w, h - r],
        ])
            node.add_texture_rectangle(new Clutter.ActorBox({x1, y1, x2, y2}), x1 / w, y1 / h, x2 / w, y2 / h);
        root.add_child(node);
    }
});

export class EdgeLight {
    constructor(settings, onStream) {
        this._onStream = onStream;
        this._settings = settings;
        this._watchers = new Set();
        this._pages = new Map();
        this._shown = false;

        this._frame = new Frame();
        this._frame.connect('destroy', () => {
            // The compositor can dispose stage actors before the last focus change.
            this._frame = null;
        });
        Main.layoutManager.addTopChrome(this._frame);

        settings.connectObject('changed', (_settings, key) => {
            if (key !== 'enabled' && !key.startsWith('edge-light'))
                return;
            // Switching the light off and on picks the call's page again.
            if (!this._wanted())
                this._forgetPages();
            this._sync();
        }, this);
        Main.layoutManager.connectObject('monitors-changed', () => this._place(), this);

        this._pending = new Gio.Cancellable();
        this._owners = null;
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START,
            null, 'com.vasjan.Tuxera', '/com/vasjan/Tuxera', 'com.vasjan.Tuxera',
            this._pending, (_source, result) => {
                if (this._pending.is_cancelled())
                    return;
                try {
                    this._owners = Gio.DBusProxy.new_for_bus_finish(result);
                    this._owners.connectObject(
                        'g-properties-changed', () => this._sync(),
                        'notify::g-name-owner', () => this._sync(), this);
                    this._sync();
                } catch (error) {
                    console.error('Tuxera cannot identify camera clients', error);
                }
            });
        global.display.connectObject('notify::focus-window', () => this._sync(), this);
        Main.overview.connectObject('showing', () => this._sync(),
            'hidden', () => this._sync(), this);

        // Whoever watches the screen, shared or recorded, should not see the light.
        global.backend.get_remote_access_controller()?.connectObject('new-handle', (_controller, handle) => {
            this._watchers.add(handle);
            handle.connectObject('stopped', () => {
                this._watchers.delete(handle);
                this._sync();
            }, this);
            this._sync();
        }, this);

        this._place();
        this._sync();
    }

    // Keep the ring around the built-in camera, even with another primary display.
    _place() {
        const displays = global.backend.get_monitor_manager().get_logical_monitors();
        const panel = displays?.find(d => d.get_monitors().some(m => m.is_builtin()));
        const monitor = panel ? Main.layoutManager.monitors[panel.get_number()] : Main.layoutManager.primaryMonitor;
        if (!monitor || !this._frame)
            return;
        this._frame.set_position(monitor.x, monitor.y);
        this._frame.set_size(monitor.width, monitor.height);
    }

    _wanted() {
        return this._settings.get_boolean('enabled') && this._settings.get_boolean('edge-light');
    }

    _forgetPages() {
        this._pages.forEach(({window}) => window.disconnectObject(this));
        this._pages.clear();
    }

    // Whether the focused window shows the page or view that uses the camera.
    _cameraInView() {
        const clients = this._owners?.g_name_owner
            ? this._owners.get_cached_property('CameraPids')?.deepUnpack() ?? [] : [];
        for (const [pid, page] of this._pages) {
            if (!clients.includes(pid)) {
                page.window.disconnectObject(this);
                this._pages.delete(pid);
            }
        }
        const window = global.display.focus_window;
        if (!window || Main.overview.visible || !clients.includes(window.get_pid()))
            return false;
        // PipeWire reports processes, not windows or tabs. Remember what each
        // client showed first, for the duration of its stream.
        const pid = window.get_pid();
        if (!this._pages.has(pid)) {
            this._pages.set(pid, {window, title: window.title});
            window.connectObject(
                'unmanaged', () => this._pages.delete(pid),
                'notify::title', () => this._sync(), this);
        }
        const page = this._pages.get(pid);
        return page.window === window && samePage(page.title, window.title, window.get_wm_class());
    }

    _sync() {
        if (!this._frame)
            return;
        const lux = this._owners?.get_cached_property('AmbientLux')?.unpack() ?? -1;
        const adapt = this._settings.get_boolean('edge-light-adaptive') && lux >= 0;
        const dark = 1 / (1 + lux / 50);
        const brightness = this._settings.get_double('edge-light-brightness');
        const warmth = this._settings.get_double('edge-light-warmth');
        this._frame.setLook(
            adapt ? brightness * (0.3 + 0.7 * dark) : brightness,
            this._settings.get_double('edge-light-width'),
            adapt ? Math.min(1, warmth + 0.22 * dark) : warmth);

        const streaming = this._watchers.size === 0 && this._owners?.g_name_owner &&
            this._owners.get_cached_property('Streaming')?.unpack();
        this._onStream(streaming ? this._owners : null);
        const show = this._wanted() &&
            this._watchers.size === 0 &&
            this._cameraInView() &&
            (!this._settings.get_boolean('edge-light-dim-only') ||
                this._owners.get_cached_property('DimRoom')?.unpack() === true);
        if (show !== this._shown)
            this._show(show);
    }

    _show(show) {
        this._shown = show;
        const tracker = global.backend.get_cursor_tracker();
        if (show) {
            // A fullscreen window that bypasses the compositor would cover the light.
            global.compositor.disable_unredirect();
            tracker.connectObject('position-invalidated', () => this._followPointer(), this);
            this._followPointer();
            this._frame.show();
        } else {
            global.compositor.enable_unredirect();
            tracker.disconnectObject(this);
        }
        this._frame.ease({
            opacity: show ? 255 : 0,
            duration: FADE_MS,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onComplete: () => {
                if (this._frame)
                    this._frame.visible = this._shown;
            },
        });
    }

    _followPointer() {
        const [x, y] = global.get_pointer();
        this._frame?.movePointer(x, y);
    }

    destroy() {
        if (this._shown) {
            global.compositor.enable_unredirect();
            global.backend.get_cursor_tracker().disconnectObject(this);
        }
        this._settings.disconnectObject(this);
        this._pending.cancel();
        this._owners?.disconnectObject(this);
        this._owners = null;
        global.display.disconnectObject(this);
        Main.overview.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        global.backend.get_remote_access_controller()?.disconnectObject(this);
        this._watchers.forEach(handle => handle.disconnectObject(this));
        this._watchers.clear();
        this._forgetPages();
        this._frame?.remove_all_transitions();
        this._frame?.destroy();
        this._frame = null;
    }
}
