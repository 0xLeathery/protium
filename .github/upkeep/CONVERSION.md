# Converting project drafts on macOS

The maintainer's Mac checks the four public Protium boards at login and every
five minutes while awake and signed in. Move a draft to **In Progress** and
leave it there until an issue number appears. It is still the same card.
A move through In Progress between scans can be missed. If you move an item
back before it is checked, it stays a draft. Conversion cannot be undone by
moving a card back. It publishes the draft title and body as a public issue
in 0xLeathery/protium, so check the text before moving it.

The helper uses the current GitHub CLI login. It verifies the account,
repository and project IDs, board visibility and repository link. It checks
the draft identity and status again before conversion. There is a small
interval between that read and the GitHub mutation. It leaves archived items,
existing issues and PRs alone. It does not link PRs or decide when work is
complete. Use the issue number when linking the PR in GitHub's Development
sidebar. Moving to Done can close the issue, so verify the work first.

## Installation and checks

Only the designated maintainer needs this agent. It requires macOS, Python 3
at `/usr/bin/python3` and `/opt/homebrew/bin/gh` signed into GitHub as the
project owner with project and repository access. No new token is stored.
Run the tests, preview the counts and install once from this checkout.

```sh
/usr/bin/python3 -B -m unittest discover -s .github/upkeep
/usr/bin/python3 -IB .github/upkeep/convert_drafts.py
.github/upkeep/install-conversion-agent
```

The installed copy runs independently of the checkout. Inspect it with

```sh
launchctl print "gui/$(id -u)/com.protium.project-sync"
cat "$HOME/Library/Application Support/ProtiumProjectSync/last-run.json"
```

An idle agent between runs is expected. Look for exit code 0, a recent UTC
timestamp and `ok: true`. The report replaces only the previous run's counts,
converted issue numbers and any error category. It contains no issue text or
credentials. Check connectivity and `gh auth status` if a scan fails. The next
run rechecks GitHub before writing. After an ambiguous failure, check the
board for an issue number before taking any manual action.

To pause this specific agent, use
`launchctl bootout "gui/$(id -u)/com.protium.project-sync"`.
For a permanent stop, also move the plist out of `~/Library/LaunchAgents/`.
To update, back up that plist and the installed ProtiumProjectSync directory,
move both aside after stopping the agent, and rerun the installer.
