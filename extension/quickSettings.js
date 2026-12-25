import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';

import {Preview} from './preview.js';

const SERVICE_NAME = 'com.vasjan.Tuxera';

// A labelled slider bound to a double in the settings, over the key's whole range.
class SliderItem extends PopupMenu.PopupBaseMenuItem {
    static {
        GObject.registerClass(this);
    }

    constructor(settings, key, title) {
        super({activate: false, can_focus: false});
        const [min, max] = settings.settings_schema.get_key(key).get_range().deepUnpack()[1].deepUnpack();
        this._read = () => (settings.get_double(key) - min) / (max - min);

        this.label = new St.Label({text: title, style_class: 'tuxera-slider-label'});
        this.slider = new Slider(this._read());
        if (key.endsWith('zoom')) {
            for (const mark of [1, 1.5, 2, 2.5, 3]) {
                if (mark >= min)
                    this.slider.addMark((mark - min) / (max - min));
            }
            const update = () => (this.label.text = `Zoom  ${settings.get_double(key).toFixed(2)}×`);
            settings.connectObject(`changed::${key}`, update, this);
            update();
        }
        this.slider.x_expand = true;
        this.slider.accessible_name = title;
        this.add_child(this.label);
        this.add_child(this.slider);

        this.slider.connect('notify::value', () => {
            if (this._syncing)
                return;
            settings.set_double(key, min + this.slider.value * (max - min));
        });
        settings.connectObject(`changed::${key}`, () => this._sync(), this);
    }

    _sync() {
        if (Math.abs(this.slider.value - this._read()) < 1e-6)
            return;
        this._syncing = true;
        this.slider.value = this._read();
        this._syncing = false;
    }
}

// Keep the Video menu open while changing effects and checking the preview.
class EffectSwitch extends PopupMenu.PopupSwitchMenuItem {
    static {
        GObject.registerClass(this);
    }

    activate() {
        this.toggle();
    }
}

function switchItem(settings, key, title) {
    const item = new EffectSwitch(title, settings.get_boolean(key));
    item.connect('toggled', (_item, state) => settings.set_boolean(key, state));
    settings.connectObject(`changed::${key}`, () => item.setToggleState(settings.get_boolean(key)), item);
    return item;
}

class CameraToggle extends QuickMenuToggle {
    static {
        GObject.registerClass(this);
    }

    constructor(settings) {
        super({title: 'Tuxera', iconName: 'camera-web-symbolic', toggleMode: true});
        this._settings = settings;
        settings.bind('enabled', this, 'checked', Gio.SettingsBindFlags.DEFAULT);

        this.menu.setHeader('camera-web-symbolic', 'Tuxera');

        // Keep the title fixed and let all controls, including the preview,
        // scroll together on small displays and at large text scales.
        this._section = new PopupMenu.PopupMenuSection();
        this._scroll = new St.ScrollView({
            child: this._section.box, clip_to_allocation: true,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            overlay_scrollbars: false, x_expand: true,
        });
        this._section.actor = this._scroll;
        this._scroll._delegate = this._section;
        this.menu.addMenuItem(this._section);
        Main.layoutManager.connectObject('monitors-changed', () => this._resizeMenu(), this);
        this._resizeMenu();
        this._stream = null;
        this._preview = new Preview(settings);
        this._section.addMenuItem(this._preview);
        this._controls = new PopupMenu.PopupMenuSection();
        this._section.addMenuItem(this._controls);
        this._controls.addMenuItem(switchItem(settings, 'center-stage', 'Center Stage'));
        this._trackingZoom = new SliderItem(settings, 'tracking-zoom', 'Zoom');
        this._manualZoom = new SliderItem(settings, 'zoom', 'Zoom');
        this._controls.addMenuItem(this._trackingZoom);
        this._controls.addMenuItem(this._manualZoom);
        this._manual = new PopupMenu.PopupBaseMenuItem({activate: false, can_focus: false});
        const reset = new St.Button({label: 'Reset', style_class: 'tuxera-options', can_focus: true});
        reset.connect('clicked', () => {
            for (const key of ['pan-x', 'pan-y', 'zoom'])
                settings.reset(key);
        });
        this._recenter = new St.Button({label: 'Recenter', style_class: 'tuxera-options', can_focus: true});
        this._recenter.connect('clicked', () => {
            this._stream?.call('Recenter', null, Gio.DBusCallFlags.NO_AUTO_START, 1000, null, null);
        });
        this._manual.add_child(new St.Label({text: 'Drag to pan', x_expand: true}));
        this._manual.add_child(this._recenter);
        this._manual.add_child(reset);
        this._controls.addMenuItem(this._manual);
        this._controls.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._effects = [];
        this._effect('portrait', 'Portrait', [new SliderItem(settings, 'portrait-strength', 'Blur')]);
        this._effect('studio-light', 'Studio Light', [new SliderItem(settings, 'studio-light-strength', 'Intensity')]);
        this._effect('edge-light', 'Edge Light', [
            new SliderItem(settings, 'edge-light-brightness', 'Brightness'),
            new SliderItem(settings, 'edge-light-warmth', 'Warmth'),
            switchItem(settings, 'edge-light-dim-only', 'Automatic in Low Light'),
            switchItem(settings, 'edge-light-adaptive', 'Adaptive Edge Light'),
        ]);
        this.menu.connect('open-state-changed', (_menu, open) => {
            if (open) {
                this._resizeMenu();
                this._scroll.vadjustment.value = 0;
            }
            this._sync();
        });

        settings.connectObject('changed', () => this._sync(), this);
        this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, SERVICE_NAME, Gio.BusNameWatcherFlags.NONE,
            () => this._setRunning(true), () => this._setRunning(false));
        this.connect('destroy', () => Gio.bus_unwatch_name(this._watch));
        this._setRunning(false);
    }

    _resizeMenu() {
        const monitor = Main.layoutManager.primaryMonitor;
        const height = monitor?.height ?? 800;
        const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const bottom = this.mapped ? this.get_transformed_position()[1] + this.height : 0;
        // Reserve space for the header, menu padding and the bottom margin.
        const remaining = (height + (monitor?.y ?? 0) - bottom) / scale - 116;
        const available = Math.max(140, Math.floor(Math.min(488, height / scale * 0.48, remaining)));
        this._scroll.set_style(`max-height: ${available}px;`);
    }

    _effect(key, title, items) {
        const toggle = switchItem(this._settings, key, title);
        const arrow = new St.Icon({icon_name: 'go-next-symbolic', icon_size: 14});
        const button = new St.Button({child: arrow, style_class: 'tuxera-options',
            accessible_name: `${title} options`, can_focus: true});
        toggle.add_child(button);
        this._controls.addMenuItem(toggle);
        items.forEach(item => this._controls.addMenuItem(item));
        this._effects.push({key, title, arrow, items, button});
        button.connect('clicked', () => {
            this._expanded = this._expanded === key ? null : key;
            this._sync();
        });
    }

    setStream(proxy) {
        if (this._stream !== proxy) {
            this._stream = proxy;
            this._setRunning(this._running);
        }
    }

    _setRunning(running) {
        this._running = running;
        this._sync();
    }

    _sync() {
        const s = this._settings;
        const on = s.get_boolean('enabled');
        const tracking = s.get_boolean('center-stage');
        this._trackingZoom.visible = tracking;
        this._manualZoom.visible = !tracking;
        const manual = on && !tracking && s.get_double('zoom') > 1.001;
        this._manual.visible = manual && !!this._stream;
        this._preview.sync(this._stream, this.menu.isOpen, manual);
        for (const {key, arrow, items, button} of this._effects) {
            button.visible = s.get_boolean(key);
            const expanded = button.visible && this._expanded === key;
            arrow.icon_name = expanded ? 'go-down-symbolic' : 'go-next-symbolic';
            items.forEach(item => (item.visible = expanded));
        }
        this._controls.actor.visible = on;
        this.menu.setHeader('camera-web-symbolic', 'Tuxera',
            !this._running ? 'Camera service offline'
                : !on ? 'Off. Apps get the plain camera'
                    : this._stream ? '' : 'Choose Tuxera in your app');

        const active = [['center-stage', 'Center Stage'], ...this._effects.map(e => [e.key, e.title])]
            .filter(([key]) => s.get_boolean(key)).map(([_key, title]) => title);
        if (manual)
            active.unshift(`${s.get_double('zoom').toFixed(1)}×`);
        this.subtitle = !this._running ? 'Service off'
            : !on ? 'Off'
                : active.length > 1 ? `${active.length} effects` : active[0] ?? 'No effects';
    }
}

export class Indicator extends SystemIndicator {
    static {
        GObject.registerClass(this);
    }

    constructor(settings, openPreferences) {
        super();
        const camera = new CameraToggle(settings);
        this.quickSettingsItems.push(camera);
        const preferences = new St.Button({
            style_class: 'icon-button flat', can_focus: true,
            accessible_name: 'Tuxera Settings',
            child: new St.Icon({icon_name: 'emblem-system-symbolic', icon_size: 16}),
        });
        preferences.connect('clicked', () => {
            camera.menu.close();
            Main.panel.statusArea.quickSettings.menu.close();
            openPreferences();
        });
        camera.menu.addHeaderSuffix(preferences);
    }

    setStream(proxy) {
        this.quickSettingsItems[0].setStream(proxy);
    }

    destroy() {
        this.quickSettingsItems.forEach(item => item.destroy());
        super.destroy();
    }
}
