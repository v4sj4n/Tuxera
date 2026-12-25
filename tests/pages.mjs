// Run with gjs -m tests/pages.mjs
import System from 'system';
import {samePage} from '../extension/pages.mjs';

let failed = 0;
for (const [expected, call, now, app] of [
    // The page renames itself during the call.
    [true, 'Meet - Brave', 'Meet – abc-defg-hij - Brave', 'brave-browser'],
    [true, 'Meet – abc-defg-hij - Brave', '(1) Meet – abc-defg-hij - Brave', 'brave-browser'],
    [true, 'Standup | Microsoft Teams — Mozilla Firefox', '(3) Standup | Microsoft Teams — Mozilla Firefox', 'firefox'],
    // Another tab.
    [false, 'Meet – abc-defg-hij - Brave', 'v4sj4n/Tuxera: Mac-style camera effects - Brave', 'brave-browser'],
    [false, 'Meet – abc-defg-hij - Brave', 'New Tab - Brave', 'brave-browser'],
    [false, 'Standup | Microsoft Teams — Mozilla Firefox', 'Mozilla Firefox', 'org.mozilla.firefox'],
    [false, 'Webcam Test - Google Chrome', 'Inbox (4) - Gmail - Google Chrome', 'google-chrome'],
    // Another view in an app whose name is in every title.
    [false, 'Discord | General | Friends', 'Discord | @someone', 'discord'],
    [false, 'Discord | General | Friends', 'Discord | @someone', 'vesktop'],
    [true, 'Discord | General | Friends', '● Discord | General | Friends', 'discord'],
    // No page name to compare: leave the light alone.
    [true, 'Cheese', 'Cheese', 'org.gnome.Cheese'],
    [true, '', 'Anything', null],
]) {
    if (samePage(call, now, app) !== expected) {
        printerr(`FAILED: "${call}" → "${now}" should be ${expected}`);
        failed++;
    }
}
print(failed ? `${failed} failed` : 'Page tests passed');
System.exit(failed ? 1 : 0);
