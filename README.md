# Random Access

**Explore the internet through the things strangers love.**

Random Access is a small public shelf of folders made by whoever shows up. Each folder is a tiny collection of links someone thinks is worth sharing. Open one, poke around, shuffle for another, or build your own.

**Try it live:** [random-access.vercel.app](https://random-access.vercel.app)

## What it does

- **Make a folder.** Pick a name, write a short bio, choose a look, and add 3 to 12 links. No account, no email, no sign-up.
- **Share it.** Your folder appears on the shared shelf for everyone.
- **Look after it.** Your browser keeps a private key, so only you can edit or remove the folder on that browser.
- **Report anything off.** Anyone can report a folder or a single pick, and a moderator can hide it.
- **No extra baggage.** No uploads, direct messages, tracking, ads or payments.

## A quick tour of the files

You do not need to read the code to understand the project. Here is the plain-English version:

| File | What it is |
| --- | --- |
| `index.html` | The public page: the glass desktop, folder builder and shelf. |
| `moderation.html` | The private moderator page for reviewing reports. |
| `server.py` | The shared shelf's server: folders, reports, moderation and storage. |
| `api/shelf.py` | The entry point the hosting platform calls. |
| `seed.json` | The five sample folders that appear on an empty shelf. |
| `tests/` | Automatic checks and the evidence they leave behind. |
| `DEPLOY.md` | Step-by-step notes for putting your own copy online. |

`BRIEF.md`, `SPEC.md`, `NOTES.md`, `FEATURE_MAP.md` and `DATA_SCHEMA.md` are the working notes and design decisions from building it.

## Run it on your own computer

You need Python 3.13. From this folder run:

```sh
python3 server.py
```

Then open [http://127.0.0.1:8799/](http://127.0.0.1:8799/). Data stays on your machine as a small local database. For the private moderation page, use `/moderation` with the local key in `data/moderator-token`, or set `RA_MODERATOR_TOKEN` before starting. Other optional settings are `RA_DATA`, `RA_HOST` and `RA_PORT`. [Deploying to Vercel](DEPLOY.md) explains the hosted setup with Neon instead.

## Automatic checks

Use Python 3.13 with Playwright for Python and its Chromium browser available (tested with Playwright 1.66.1). For a new test environment, the prerequisite commands are `python3 -m pip install playwright==1.66.1` and `python3 -m playwright install chromium`. Leave ports 8807, 8811 and 8812 free.

```sh
python3 tests/check_shared.py && python3 tests/check_shared.py --function && python3 tests/check_workers.py
```

Both browser runs exercise the same HTTP contracts using temporary data. The first runs the local app. The second loads the actual function class with a test-only SQLite substitute for the Postgres driver. The last test runs two worker processes against one temporary store. The substitute uses a database-wide write lock. It cannot verify Postgres syntax, lock granularity, TLS, Vercel routing or the integration. No test needs cloud credentials. See the saved output in [`tests/evidence`](tests/evidence).

## License

[MIT](LICENSE). You can copy, modify, share, host or build on this project, including for commercial use, as long as the copyright notice is kept. Contributions are welcome.
