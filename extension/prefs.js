import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

import {addControls} from './controls.js';

export default class TuxeraPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        addControls(window, this.getSettings());
    }
}
