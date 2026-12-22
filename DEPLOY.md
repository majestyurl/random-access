# Putting the shelf on a host

This is not live. Do not publish it from this file.

The site is one Python process and a sqlite file in `data/`. Any host that can run `python3 server.py` and keep that folder across restarts can serve it. A host that wipes the disk will forget every folder.

Before a public address:

1. Set `RA_MODERATOR_TOKEN` in the host’s private environment. Do not put it in the page, the repo, or a chat.
2. Set `RA_HOST` to `0.0.0.0` only on that host, and `RA_PORT` to the port it assigns.
3. Keep `data/` private. It holds the folders and, if you did not set a token, the local moderator key.
4. The page allows network calls only back to itself (`connect-src 'self'`). Do not add analytics, embeds, or a third-party script.

A custom web name is optional and is a yearly fee. This runbook does not sign up for a host and does not spend money. poteto chooses the host with maj.
