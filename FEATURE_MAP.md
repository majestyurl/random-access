# Random Access · review guide

Download **index.html** from this branch and open it in a modern browser with JavaScript enabled. GitHub’s file view shows source. No dependencies or build. For a browser that requires localhost, serve a directory containing just that file with `python3 -m http.server 8786 --bind 127.0.0.1` and visit `http://127.0.0.1:8786/`.

## File map

- SPEC.md and BUILDER-BRIEF.md hold the original requirements. BRIEF.md summarizes the first slice. They are unchanged on this branch. NOTES.md records design choices and boundaries. DATA_SCHEMA.md describes the browser-only folder record.
- index.html includes the desktop, styles, inline artwork, dialog, folder editor and logic. Search for `landscape` for the wallpaper, `people` for profiles and picks, `prints` and `fileIcon` for personalization, `showFolder` for link rendering, `drawIndex` for selection, `room.showModal` for server controls, and `editor.onsubmit` for saving a folder.
- Each owner has a name, job, bio, ink and tint colors, picture key, caption and picks. Each pick has a title, kind, URL and note. A saved folder uses the same shape, with its look chosen from the five free sample looks. Only the current index, the rendered page and `localStorage` key `random-access.folders.v1` change.

## Repeatable checks and observed results

1. Open the desktop. Confirm the local clock, advisory and blinking corner server. Click the illustrated folder or press Tab then Enter on Open a random folder. No login. Look for four different destinations, a taped print, job, voice and personal reasons. All five profiles rendered. Kit collects pixel lettering and old homepages, while Sol’s music times cleanup after dinner.
2. Open orbit_9’s The Deep Sea. A second browser tab opened at https://neal.fun/deep-sea/ with title The Deep Sea. The original tab kept orbit_9. All 20 anchors passed the checks below. The collection includes songs, video, personal sites, interactive experiments, a game, film and books. External pages were checked by web lookup, not all played or browsed end to end.
3. Tab through the four links to Open another folder and press Space. Follow with two consecutive mouse clicks. Observed orbit_9 → sol → dot → sol with the same performance.timeOrigin. Returning after a different person is allowed.
4. Click Server. Check the illustrative $28.00 cost, $19.50 contributed and 99.96% uptime. Shift+Tab from Close and press Enter on Keep the lights on. It explains payments are off. Escape restored focus to Server and kept Sol. Close also preserved Kit on a narrow screen. No payment or background requests.
5. Check at 1440×900, 390×844 and 320×568. Desktop showed the profile beside the links. Narrow layouts stacked them without horizontal overflow. At 320 all five folders had visible controls at least 48 px high. The funding dialog fit after its explanation appeared. With reduced motion the animation count was zero. Tests used a desktop browser with viewport emulation and loopback HTTP. Physical touch, screen readers, file-scheme launch and other browser engines were not exercised.

Checks 1–5 are the prototype results already on 1052ddf. This branch did not repeat them in a browser.

### Deterministic browser check

Run in the page console after opening the desktop. This cycles through all owners without following any links. It samples a uniform grid of inputs, not a random run. On the five sample owners, expected and previously observed results were 1,000 per initial owner, then zero self picks and 1,250 per other owner for each row.

```js
{
  const urls = new Set();
  for (let i = -1; i < people.length; i++) {
    const bins = Array(people.length).fill(0);
    for (let n = 0; n < 5000; n++) bins[drawIndex(people.length,i,()=>n/5000)]++;
    console.log(i, bins);
    console.assert(bins.every((v,k)=>v===(i<0 ? 1000 : k===i ? 0 : 1250)));
    if (i < 0) continue;
    showFolder(i);
    console.assert(document.links.length===4);
    [...document.links].forEach((a,j)=>{
      const pick = people[i].picks[j];
      urls.add(a.href);
      console.assert(a.href===pick.url && a.protocol==='https:' &&
        a.innerText.includes(a.hostname) && a.innerText.includes(pick.note) &&
        a.target==='_blank' && a.rel==='noopener noreferrer');
    });
    console.assert(document.documentElement.scrollWidth===innerWidth);
    console.assert([...document.querySelectorAll('a,button')].every(el=>!el.offsetWidth || el.offsetHeight>=44));
  }
  console.assert(urls.size===20);
}
```

## Make a folder

Saved folders join `people` and use the same `drawIndex`. A JavaScriptCore run of that function on 21 Dec 2026:

- Five owners, 5,000-step grid: desk 1,000 each. Each current owner: 0 self and 1,250 for every other owner.
- Six owners (five samples plus one saved folder): self stays 0. Each of the other five gets 1,000. The desk split is 834, 833, 833, 834, 833, 833 because 5,000 does not divide by 6. The odds stay equal; the one-count wobble is the grid, not a favored owner.

The page was served from this build at http://127.0.0.1:8797/ on 21 Dec 2026 (eight successful document loads). This continuation did not repeat keyboard creation, reload, invalid-link messages, 320px targets, reduced motion or landscape viewports in a browser. Content-Security-Policy in the file is `default-src 'none'`. User text is assigned with `textContent`. Payments stay off. There is no account, upload, message or network call before a link is followed.

Not in this slice: public submissions, link screening, moderation, hosting and real payments.
