# Launching Random Access on Vercel

Only someone deploying their own copy should do this. Importing a repository can publish a production URL. Use Hobby only if eligible, and stop if any step requires payment or a paid plan.

## Dashboard

1. In the [Vercel Marketplace](https://vercel.com/marketplace/neon) choose Neon, Install, the hosting team, then the Vercel-managed integration and Free plan. Create a dedicated Postgres database in the function region or nearby. Skip connecting a project until import. Postgres keeps writes across worker shutdowns and redeploys and supports transactional locks for reports and moderation. See [Neon’s integration guide](https://neon.com/docs/guides/vercel-native-integration).
2. In Vercel, choose Add New → Project → Import Git Repository. Grant access only to your copy of the random-access repo (fork it first if you do not own it). Use the approved main revision, repository root, Other preset, default build and install commands. Leave the output setting to vercel.json. Only public/ is static. Every application route goes to the [Python function](https://vercel.com/docs/functions/runtimes/python/api-directory) in api/shelf.py.
3. Under Environment Variables add RA_MODERATOR_TOKEN for Production only. Generate at least 32 random bytes as URL-safe text in a password manager, save there and paste privately. Mark sensitive where available. No client prefix. Do not use the local key. Rotate through Settings → Environment Variables and redeploy.
4. Choose Deploy to create the project. Until storage is connected the function deliberately fails closed. In Storage → the Neon database → Connect to Project, select the project and Production only. Leave the prefix blank and preview branching off. Confirm DATABASE_URL (pooled) appears under Settings → Environment Variables. These are the only two names the app reads in production. Keep preview and development off production data.
5. In Deployments choose the approved main build → … → Redeploy → Production. No CLI, SQL setup, separate server, analytics or custom domain. Cold start initializes tables and seeds an empty shelf under a transaction lock. Local data is never imported. Keep the database connected for subsequent builds.

## Before sharing the address

Verify HTTPS / and /moderation, five samples on a fresh database, 401 from /api/moderation/reports without a token and 404 from /server.py, /seed.json and /data/moderator-token. Create a test folder, check another browser, edit as owner, report one pick, redeploy the same revision and confirm the folder, owner access and private report survive. Hide that pick then remove the folder and check both browsers after focus or shuffle. Test the 31st write refusal and independent network access. Verify [Vercel’s client IP header](https://vercel.com/docs/headers/request-headers) without another proxy. Missing IP shares one fallback bucket.

Watch free usage and function response sizes. The full shelf and inbox each travel in one response. Add pagination before approaching platform limits. If checks fail, hold launch and restrict access. Roll back only to a compatible production build using the same database. Redeploying code does not undo data changes.
