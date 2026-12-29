# cloudflare-token-manager

One wide Cloudflare token that never ends is easy to make and bad to lose. This plugin replaces it with
one narrow token per job, listed in a file you can read in a pull request.

1. Your repo's `tokens.tf` says each token's name, what it may do, and which `.env` variable gets it.
2. You make one **seed** token on the Cloudflare dashboard. It must end tomorrow at the latest.
3. In your own terminal, `make tokens-first-run` asks for the seed at a hidden prompt, shows the plan,
   makes the tokens, saves them encrypted, tries them, and offers to delete the seed.

Claude can write `tokens.tf` and run the read-only plan, check and audit. It never sees a token.

**Needs:** Docker (it runs OpenTofu), `dotenvx`, the LastPass command line (`lpass`, for backups of the
encrypted state and its unlock key), Python 3, Node and `make`.

**Not tried on a live account yet:** tokens limited to one R2 bucket.

Start with "Adopt it in a repo" in
[skills/manage-cloudflare-tokens/SKILL.md](skills/manage-cloudflare-tokens/SKILL.md).
