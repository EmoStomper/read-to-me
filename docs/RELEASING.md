# Releasing

1. Bump `version` in `manifest.json` (the only version source; `read-aloud --version` reads it) and add a `CHANGELOG.md` entry.
2. If a dependency changed: edit `requirements.txt`, then regenerate the lock with hashes, pinned to versions you have tested:
   `uv pip compile --generate-hashes --python-version 3.12 --python-platform x86_64-manylinux_2_28 requirements.txt -o requirements.lock --no-header`
   Installed users get a notification to re-run `read-aloud-setup` after `omarchy plugin update` (the service compares the lock's hash with the one setup recorded). Update `THIRD_PARTY.md`.
3. Gates, once: `uv run --no-project --python 3.12 --with pytest pytest tests`, `omarchy plugin validate .`, `read-aloud --doctor`.
4. Run the hand checklist (`.claude/reports/blue-team-plan-2026-12-01.md`, section 4) for anything touching Super+R, the clipboard, key sending, setup or uninstall.
5. Commit, tag `vX.Y.Z` (signed: `git tag -s`), push the commit and the tag.
6. Marketplace: a new commit shows as "Update unverified" until it is verified. Use the marketplace's verification/update request for the listing and give the **full 40-character commit SHA** of the tag (`git rev-parse vX.Y.Z^{commit}`). Respond to the bot's validation and security-baseline comments on the same issue; never open a duplicate submission.
