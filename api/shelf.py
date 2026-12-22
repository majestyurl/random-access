"""Vercel entry point. Never initialize a local shelf on a worker."""
import os

if not os.environ.get("DATABASE_URL") or not os.environ.get("RA_MODERATOR_TOKEN", "").strip():
    raise RuntimeError("Missing shelf configuration")

import server

server.initialize(hosted=True)


class handler(server.Shelf):
    def client_ip(self):
        return self.headers.get("x-vercel-forwarded-for", "").split(",")[0].strip() or "unknown"
