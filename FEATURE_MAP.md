# Random Access · review guide

## Shared shelf

Run `python3 server.py` and open http://127.0.0.1:8799/. Do not open `index.html` as a file. The shelf is the server.

1. Open the address in two browsers, or one browser and a private window.
2. In the first, make a folder with three picks. It appears in the second without a reload of the server. If the second page was already open, click back into that window or shuffle. The new folder is there.
3. Stop the server and start `python3 server.py` again. The folder is still there.
4. Shuffle. With the five samples plus one saved folder, the console snippet below expects 1,000 from the desk and 1,200 for every other folder, and 0 for the folder already open.
5. Report the folder or one pick. Open http://127.0.0.1:8799/moderation, paste the key from `data/moderator-token` or `RA_MODERATOR_TOKEN`, and hide that pick or the whole folder. A page that was already open drops the hidden pick or folder when you return to the window, shuffle, or open that folder again. You do not have to reload the address. Removing your own folder also closes its reports, and the keyboard focus lands on Make a folder.
6. A blank field, `javascript:alert(1)`, `https://malware.test/a`, `https://example.com:`, and `https://example.com:65536/` are refused. The server answers 400 for that last link and keeps running. `https://example.com:443/x` is kept. A name that looks like HTML is shown as text. A report with `pickIndex: true`, or a folder sent as plain text instead of JSON, is refused.
7. Keyboard: Tab reaches the illustrated folder, Open a random folder, and Make a folder. Saving, shuffling, and opening a pick work from the keyboard.
8. At 320, 360 and 390px wide the page does not scroll sideways. Buttons on screen, including Report this folder and Cancel in the report box, are at least 44px wide and 44px tall. On a phone width the report buttons sit on their own row under the name, not squeezed beside it.

```js
{
  const count = people.length;
  const steps = count * (count - 1) * 200;
  const expectDesk = steps / count;
  const expectOther = steps / (count - 1);
  for (let i = -1; i < count; i++) {
    const bins = Array(count).fill(0);
    for (let n = 0; n < steps; n++) bins[drawIndex(count, i, () => n / steps)]++;
    console.assert(bins.every((v, k) => v === (i < 0 ? expectDesk : k === i ? 0 : expectOther)));
  }
}
```

# Original review guide

Download **index.html** from this branch and open it in a modern browser with JavaScript enabled. GitHub’s file view shows source. No dependencies or build. For a browser that requires localhost, serve a directory containing just that file with `python3 -m http.server 8786 --bind 127.0.0.1` and visit `http://127.0.0.1:8786/`.

## File map

- SPEC.md and BUILDER-BRIEF.md hold the original requirements. BRIEF.md is the shared-shelf note. NOTES.md records design choices and boundaries. DATA_SCHEMA.md describes the server database. The steps under “Original review guide” are the earlier local-only check. On this branch a save goes to the server, and the browser keeps only a private creator key.
- index.html includes the desktop, styles, inline artwork, dialog, folder editor and logic. Search for `landscape` for the wallpaper, `people` for profiles and picks, `showFolder` for link rendering, `drawIndex` for selection, `room.showModal` for server controls, and `editor.onsubmit` for saving a folder.
- Each owner has a name, job, bio, ink and tint colors, picture key, caption and picks. Each pick has a title, kind, URL and note. A saved folder uses the same shape, with its look chosen from the five free sample looks. The shared collection is `data/folders.db`. The browser key `random-access.keys.v1` stores only the creator key for folders made in that browser.

## Make a folder

These steps are the repeatable check for the new slice. Run them in a fresh browser profile, then run the grid snippet below.

### Create and keep

1. Open the page. Choose **Make a folder**.
2. Enter a name, a why-it-matters note, and a look. Add three picks. Each needs a title, a kind, an `http` or `https` link, and a personal note. Add a fourth pick, remove it, and confirm the remaining picks renumber.
3. Save. The new folder opens, shows the chosen look, each note, and the real hostname on the link.
4. Reload. The folder is still in **My folders**. Open it again. The same name, note, look and picks are there.

### Reject a bad link

Try these in a pick link. Each should show the plain message “Use a full http:// or https:// link with a domain, without spaces or login details.” and should not save:

- empty
- `javascript:alert(1)`
- `https://user:pass@example.com/`
- `https://example.com:` and `https://example.com:/x` (empty port)
- `https://example.com:0/` and `https://example.com:65536/`
- a link with a space

`https://example.com:443/x` and `http://example.com:80/x` are ordinary links and should save. The hostname shown is the real destination.

Also leave the name, the why-it-matters note, a title, or a personal note blank. Each should explain what is missing and should not save. A blank title keeps Title and Kind on one row. The message sits underneath that row.

### Keyboard and small screens

Tab order on the desktop starts at the illustrated folder, then **Open a random folder**, then **Make a folder**, then **Server**. The illustration is a real button. Create, save, shuffle, choose **My folders**, and open a pick using the keyboard only. Focus uses the purple outline.

At 568×320 and 844×390 the random-folder button sits fully inside the window. At 320×568 there is no sideways scroll, and every visible button, field, and link is at least 44px tall.

### What stays quiet

Before a visitor follows a link, the page requests only itself. Saving uses this browser’s local storage. User text is shown as text, including characters that look like HTML. The server dialog still says the figures are illustrative and that payments are off. With reduced motion on, the page does not animate.

## Draw, for any number of folders

Run this in the page console after the steps above, while the saved folder is loaded (`people.length` is 6 with one saved folder, or 5 if none is saved). It uses one grid that divides evenly for that count. It does not assume four links or twenty URLs.

With six folders the grid is 6,000 steps: 1,000 each from the desk, 0 for the folder already open, and 1,200 for every other folder. With the five samples only, the same snippet uses 4,000 steps: 800 from the desk and 1,000 for every other folder.

```js
{
  const count = people.length;
  const steps = count * (count - 1) * 200;
  const expectDesk = steps / count;
  const expectOther = steps / (count - 1);
  const urls = new Set();
  for (let i = -1; i < count; i++) {
    const bins = Array(count).fill(0);
    for (let n = 0; n < steps; n++) bins[drawIndex(count, i, () => n / steps)]++;
    console.log(i, bins);
    console.assert(bins.every((v, k) => v === (i < 0 ? expectDesk : k === i ? 0 : expectOther)));
    if (i < 0) continue;
    showFolder(i);
    const picks = people[i].picks;
    console.assert(document.links.length === picks.length);
    [...document.links].forEach((a, j) => {
      const pick = picks[j];
      urls.add(a.href);
      console.assert(a.href === pick.url &&
        (a.protocol === 'https:' || a.protocol === 'http:') &&
        a.innerText.includes(a.hostname) && a.innerText.includes(pick.note) &&
        a.target === '_blank' && a.rel === 'noopener noreferrer');
    });
    console.assert(document.documentElement.scrollWidth === innerWidth);
    console.assert([...document.querySelectorAll('a,button')].every(el => !el.offsetWidth || el.offsetHeight >= 44));
  }
  const expected = new Set(people.flatMap(p => p.picks.map(pick => new URL(pick.url).href)));
  console.assert(urls.size === expected.size);
}
```

A passing run prints the bins and throws nothing. The current folder is never chosen. Every eligible folder gets the same count.

## Owner edits after moderation

New folders need 3–12 picks. Owner edits accept 1–12. Report the first and third picks of a three-pick folder, hide the first, then open **Edit my folder**. Change only the bio and save. Both remaining picks stay visible and the report follows the original third URL to position two. Hide that pick and save with one remaining. Adding either suppressed URL back must fail. Empty edits and 13 picks must fail too.

Run both shared checks in README.md for the browser and API regression, then the worker checks. See tests/evidence/owner-edit.txt for the results.
