# Random Access · review guide

Download **index.html** from the prototype branch and open it in a modern browser with JavaScript enabled. GitHub’s file view shows source. No dependencies or build. For a browser that requires localhost, serve a directory containing just that file with `python3 -m http.server 8786 --bind 127.0.0.1` and visit `http://127.0.0.1:8786/`.

## File map

- SPEC.md and BUILDER-BRIEF.md hold the original requirements. BRIEF.md summarizes the slice. NOTES.md records design choices and boundaries.
- index.html includes the desktop, styles, inline artwork, dialog and logic. Search for `landscape` for the wallpaper, `people` for profiles and picks, `prints` and `fileIcon` for personalization, `showFolder` for link rendering, `drawIndex` for selection and `room.showModal` for server controls.
- Each owner has a name, job, bio, ink and tint colors, picture key, caption and picks. Each pick has a title, kind, URL and note. Only the current index and the rendered page change during exploration.

## Repeatable checks and observed results

1. Open the desktop. Confirm the local clock, advisory and blinking corner server. Click the illustrated folder or press Tab then Enter on Open a random folder. No login. Look for four different destinations, a taped print, job, voice and personal reasons. All five profiles rendered. Kit collects pixel lettering and old homepages, while Sol’s music times cleanup after dinner.
2. Open orbit_9’s The Deep Sea. A second browser tab opened at https://neal.fun/deep-sea/ with title The Deep Sea. The original tab kept orbit_9. All 20 anchors passed the checks below. The collection includes songs, video, personal sites, interactive experiments, a game, film and books. External pages were checked by web lookup, not all played or browsed end to end.
3. Tab through the four links to Open another folder and press Space. Follow with two consecutive mouse clicks. Observed orbit_9 → sol → dot → sol with the same performance.timeOrigin. Returning after a different person is allowed.
4. Click Server. Check the illustrative $28.00 cost, $19.50 contributed and 99.96% uptime. Shift+Tab from Close and press Enter on Keep the lights on. It explains payments are off. Escape restored focus to Server and kept Sol. Close also preserved Kit on a narrow screen. No payment or background requests.
5. Check at 1440×900, 390×844 and 320×568. Desktop showed the profile beside the links. Narrow layouts stacked them without horizontal overflow. At 320 all five folders had visible controls at least 48 px high. The funding dialog fit after its explanation appeared. With reduced motion the animation count was zero. Tests used a desktop browser with viewport emulation and loopback HTTP. Physical touch, screen readers, file-scheme launch and other browser engines were not exercised.

### Deterministic browser check

Run in the page console after opening the desktop. This cycles through all owners without following any links. It samples a uniform grid of inputs, not a random run. Expected and observed results were 1,000 per initial owner, then zero self picks and 1,250 per other owner for each row. Twenty distinct links, no assertion failures.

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
