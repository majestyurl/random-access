# Random Access

Explore the internet through the things strangers love.

Live site: [random-access.vercel.app](https://random-access.vercel.app)

## Run it locally

Run `python3 server.py` from this folder and open http://127.0.0.1:8799/. Python 3.13 works without extra packages. Local browsers share SQLite in `data/folders.db`. Use `/moderation` with the private local key in `data/moderator-token` or set `RA_MODERATOR_TOKEN` before starting. Optional local settings are `RA_DATA`, `RA_HOST` and `RA_PORT`. Local mode ignores hosted database credentials. [Vercel setup](DEPLOY.md) uses Neon instead.

## Repeatable checks

Use Python 3.13 with Playwright for Python and its Chromium browser available (tested with Playwright 1.66.1). For a new test environment, the prerequisite commands are `python3 -m pip install playwright==1.66.1` and `python3 -m playwright install chromium`. Leave ports 8807, 8811 and 8812 free.

```sh
python3 tests/check_shared.py && python3 tests/check_shared.py --function && python3 tests/check_workers.py
```

Both browser runs exercise the same HTTP contracts using temporary data. The first runs the local app. The second loads the actual function class with a test-only SQLite substitute for the Postgres driver. The last test runs two worker processes against one temporary store. The substitute uses a database-wide write lock. It cannot verify Postgres syntax, lock granularity, TLS, Vercel routing or the integration. No test requires cloud credentials. See tests/evidence for output.

## License

[MIT](LICENSE). You can copy, modify, share, host or build on this project, including for commercial use, as long as the copyright notice is kept. Contributions are welcome.
