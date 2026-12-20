# Keeping internal work in GitHub Projects

Keep internal tasks as draft items for their entire lifecycle. Draft describes
the GitHub item type. The Status field tracks progress through Done. The four
boards are public, so exclude private data. Repository Issues remain available
for community feedback.

Search by the unique task key before adding a card. Keep the current conclusion,
acceptance checks and next step at the top. Append dated findings, branches,
commits and review links in the body. Preserve older evidence. Read back edits
before handing over. The original repository issues remain closed as history
after migration. Follow the project link for current work.

Use `python3 -IB .github/upkeep/review.py --task G7` to obtain the exact URL for
a card. Check the proposed PR description with `--prepare BODY_FILE` before
opening it and use `--pr NUMBER` before merging. Verify the integrated change
before marking the card Done.

## Legacy installations

The previous Mac helper converted In Progress drafts to public issues. The
installer and live conversion command are retired. Old installations run a
separate copy. Check `launchctl print "gui/$(id -u)/com.protium.project-sync"`
on any previous installation. With permission, back up the installed files,
unload the idle service and move its plist outside LaunchAgents before moving
cards. Never run the installer from an older checkout.

The original installation and recovery instructions are preserved in
[the previous version](https://github.com/0xLeathery/protium/blob/c2091afe/.github/upkeep/CONVERSION.md).
