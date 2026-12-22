# Random Access | Shared shelf

“The final product is something that random people online can show up to, build their folders, put it up there, be able to see other people's folders. That's the only reason why I'd be building this.”

A visitor opens one address, shuffles folders other people made, and can make their own without an account. The folder is stored on the server, so a second browser sees it. A private key stays in the browser that created it, only so that person can edit or remove it.

- Keep the glass desktop and the folder builder. Picks stay links. No file uploads, messages, accounts, tracking, or payments.
- A report on a folder or a pick lands in a private inbox. A moderator can hide that pick, or the whole folder, for everyone.
- Unsafe links and a small blocklist are refused. User text is shown as text.
- Done when two browsers share one shelf, a restart keeps the folders, the draw stays even, and a hidden folder disappears for both. Not deployed and not merged.

## Vercel acceptance

Serve the same page and API on Vercel. Use one free dashboard store shared by all instances and retained across deploys. Concurrent writes must preserve reports, moderation and network limits. Keep equal odds without repeats, size limits, escaping, discretion text, illustrative figures and payments off. No embeds. Keep secrets out of source and client code.

Done for review when the existing checks and repeatable API tests pass locally, a one-command local run and dashboard launch steps are documented, and a private PR targets main. Identify any checks that require hosting. No accounts, purchases, domain, merge or deployment.
