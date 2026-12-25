import Adw from 'gi://Adw?version=1';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {addControls} from './controls.js';

const app = new Adw.Application({applicationId: 'com.vasjan.Tuxera.Settings'});
app.connect('activate', () => {
    if (app.activeWindow) {
        app.activeWindow.present();
        return;
    }
    const root = Gio.File.new_for_uri(import.meta.url).get_parent();
    const schemas = Gio.SettingsSchemaSource.new_from_directory(
        root.get_child('schemas').get_path(), Gio.SettingsSchemaSource.get_default(), false);
    const settings = new Gio.Settings({
        settingsSchema: schemas.lookup('org.gnome.shell.extensions.tuxera', false),
    });
    const window = new Adw.PreferencesWindow({
        application: app, title: 'Tuxera Settings', defaultWidth: 520, defaultHeight: 620,
        searchEnabled: false,
    });
    let active = false;
    try {
        const result = Gio.DBus.session.call_sync('org.gnome.Shell', '/org/gnome/Shell',
            'org.gnome.Shell.Extensions', 'GetExtensionInfo',
            new GLib.Variant('(s)', ['tuxera@vasjan.com']), null,
            Gio.DBusCallFlags.NONE, 1000, null);
        active = result.deepUnpack()[0].state?.unpack() === 1;
    } catch {
        // Camera controls work even before GNOME has loaded the extension.
    }
    addControls(window, settings, active);
    window.present();
});
app.run([]);
