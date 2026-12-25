// Tells whether a window still shows the page the camera was started on. Compositors cannot see
// browser tabs, but a window's title changes with its tab. Shared by GNOME Shell and KWin.
// Titles are only compared here, never stored or sent anywhere.

const SEPARATORS = /\s+[-–—|•·]\s+|:\s+/;

function plain(text) {
    return text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
}

// "(2) Meet – abc-defg-hij - Brave" in brave-browser: meet, abcdefghij. The counter and the app's
// own name say nothing about the page.
function parts(title, app) {
    app = plain(app ?? '');
    return (title ?? '')
        .replace(/^\s*(?:[([]\d+\+?[)\]]|[●•*])\s*/u, '')
        .split(SEPARATORS)
        .map(plain)
        // Discord's name is in every title, whichever client or browser shows it.
        .filter(part => part && part !== 'discord' && !(app && part.length > 2 && (app.includes(part) || part.includes(app))));
}

// A call page may rename itself, as from "Meet" to "Meet – abc-defg-hij", but keeps the site's name.
export function samePage(callTitle, title, app) {
    const call = parts(callTitle, app);
    if (call.length === 0)
        return true;
    const now = parts(title, app);
    return call.some(part => now.includes(part));
}
