import Adw from 'gi://Adw?version=1';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import Gtk from 'gi://Gtk?version=4.0';
import {SettingsPreview} from './settingsPreview.js';

export function addControls(window, settings, shellReady = true) {
    function page(title, iconName) {
        const widget = new Adw.PreferencesPage({title, iconName});
        window.add(widget);
        return widget;
    }

    function group(parent, title, description = '') {
        const widget = new Adw.PreferencesGroup({title, description});
        parent.add(widget);
        return widget;
    }

    function toggle(parent, key, title, subtitle = '') {
        const row = new Adw.SwitchRow({title, subtitle});
        settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
        parent.add(row);
        return row;
    }

    function slider(parent, key, title) {
        const [lower, upper] = settings.settings_schema.get_key(key).get_range().deepUnpack()[1].deepUnpack();
        const adjustment = new Gtk.Adjustment({
            lower, upper, stepIncrement: 0.01, pageIncrement: 0.1,
        });
        settings.bind(key, adjustment, 'value', Gio.SettingsBindFlags.DEFAULT);
        const scale = new Gtk.Scale({adjustment, hexpand: true, valign: Gtk.Align.CENTER,
            widthRequest: 140, digits: 2, roundDigits: 2});
        const row = new Adw.ActionRow({title, activatableWidget: scale});
        row.add_suffix(scale);
        const update = () => {
            const value = adjustment.value;
            row.subtitle = key.endsWith('zoom') ? `${value.toFixed(2)}×` : `${Math.round(value * 100)}%`;
        };
        adjustment.connect('value-changed', update);
        update();
        parent.add(row);
        return {row, adjustment};
    }

    const camera = page('Camera', 'camera-web-symbolic');
    const preview = new SettingsPreview(window);
    preview.addTo(camera);
    const master = toggle(group(camera, ''), 'enabled', 'Tuxera',
        'Off turns off every effect and Edge Light. Apps get the plain camera.');
    const framing = group(camera, 'Framing', 'Select Tuxera in your call app. Turn off Center Stage to pan manually.');
    const tracking = toggle(framing, 'center-stage', 'Center Stage', 'Follow your face at a steady zoom');
    const trackingZoom = slider(framing, 'tracking-zoom', 'Zoom');
    const zoom = slider(framing, 'zoom', 'Zoom');
    const panX = slider(framing, 'pan-x', 'Left / right');
    const panY = slider(framing, 'pan-y', 'Up / down');
    const updatePan = () => {
        zoom.row.visible = !tracking.active;
        trackingZoom.row.visible = tracking.active;
        panX.row.visible = panY.row.visible = !tracking.active && zoom.adjustment.value > 1.001;
    };
    zoom.adjustment.connect('value-changed', updatePan);
    tracking.connect('notify::active', updatePan);
    updatePan();

    const effects = group(camera, 'Effects');
    const portrait = toggle(effects, 'portrait', 'Portrait', 'Blur the background');
    const blur = slider(effects, 'portrait-strength', 'Blur');
    portrait.bind_property('active', blur.row, 'visible', GObject.BindingFlags.SYNC_CREATE);
    const studio = toggle(effects, 'studio-light', 'Studio Light', 'Brighten your face and dim the room');
    const intensity = slider(effects, 'studio-light-strength', 'Intensity');
    studio.bind_property('active', intensity.row, 'visible', GObject.BindingFlags.SYNC_CREATE);

    const light = group(camera, 'Edge Light', shellReady
        ? 'The light hides when you switch apps, share your screen or record it.'
        : 'Log out and back in to load the Tuxera tile and Edge Light.');
    toggle(light, 'edge-light', 'Edge Light', 'Only while the camera app has focus');
    toggle(light, 'edge-light-dim-only', 'Automatic in Low Light',
        'Follow changes in room light during a call');
    toggle(light, 'edge-light-adaptive', 'Adaptive Edge Light',
        'Use a warmer, brighter light in dim rooms within your brightness limit');
    slider(light, 'edge-light-brightness', 'Brightness');
    slider(light, 'edge-light-width', 'Maximum width');
    slider(light, 'edge-light-warmth', 'Color temperature');

    const picture = page('Picture', 'video-display-symbolic');
    preview.addTo(picture);
    const detail = group(picture, 'Image quality', 'Sharpening is reduced in the dark to keep grain under control.');
    slider(detail, 'sharpness', 'Sharpness');
    toggle(detail, 'low-light', 'Low Light', 'Lift shadows and reduce color noise in dark scenes');
    toggle(detail, 'white-balance', 'Auto White Balance', 'Correct mild color casts using neutral surfaces');
    for (const section of [framing, effects, light, detail])
        master.bind_property('active', section, 'sensitive', GObject.BindingFlags.SYNC_CREATE);

    const output = group(picture, 'Video output', 'Resolution changes take effect after all camera apps disconnect. Reopen the camera picker if needed.');
    const hd = toggle(output, 'full-hd', 'Full HD', 'Send 1080p instead of 720p. Zooming crops the sensor image.');
    const saver = toggle(output, 'battery-saver', 'Battery Saver', 'Use 720p capture and output and check still scenes less often');
    saver.bind_property('active', hd, 'sensitive',
        GObject.BindingFlags.SYNC_CREATE | GObject.BindingFlags.INVERT_BOOLEAN);
}
