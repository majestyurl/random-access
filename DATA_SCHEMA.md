# Shared shelf

Vercel stores folders and reports in Neon Postgres. Local runs store them in `data/folders.db`. Each folder has an id, name, bio, look, job, picture, ink, tint, caption, picks, a hash of the creator key, whether it is one of the five samples, whether it is hidden, and a created time. Picks are title, kind, url and note.

The creator key is returned once when a folder is saved. The browser keeps it under `random-access.keys.v1`. The server stores only the hash. Sample folders have no key.

Reports have a folder id, an optional pick index, a reason (scam, malware, harassment, illegal, other), and whether they are still open. Hiding a folder sets hidden and closes its reports. Removing your own folder does the same. Hiding a pick marks that pick hidden and leaves the folder up while other picks remain. A folder with no picks left is hidden. Hidden folders and hidden picks are left out of the shelf and the draw.

The moderator key is `RA_MODERATOR_TOKEN` or, locally only, `data/moderator-token`. It is never written into the page.

The writes table holds a keyed digest of the network address and timestamps for the rolling 30-write limit. Expired rows are pruned on the next write after ten minutes. Rotation of the moderator key resets buckets. The suppressed table keeps folder-scoped URL digests so a stale owner edit cannot restore a hidden URL. Edits move open pick reports with their URL (first match for duplicate URLs) and close them when the link disappears. The inbox sends the report ID when hiding a pick to detect a stale position.
