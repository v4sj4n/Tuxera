import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {EdgeLight} from './edgeLight.js';
import {Indicator} from './quickSettings.js';

export default class Tuxera extends Extension {
    enable() {
        const settings = this.getSettings();
        this._indicator = new Indicator(settings, () => this.openPreferences());
        this._edgeLight = new EdgeLight(settings, proxy => this._indicator.setStream(proxy));
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._indicator);
    }

    disable() {
        this._edgeLight.destroy();
        this._edgeLight = null;
        this._indicator.destroy();
        this._indicator = null;
    }
}
