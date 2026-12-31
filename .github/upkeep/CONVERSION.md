# Keep community issues separate from internal planning

Track new internal work as public-safe draft items. Never convert them
into repository issues. A card is optional for PR validation. Follow
[the PR evidence instructions](../CONTRIBUTING.md#keep-projects-and-discussions-current).

## Legacy installations

The previous Mac helper converted In Progress drafts to public issues. The
installer and live conversion command are retired. Old installations run a
separate copy. Check `launchctl print "gui/$(id -u)/com.protium.project-sync"`
on any previous installation. With permission, back up the installed files,
unload the idle service and move its plist outside LaunchAgents before moving
cards. Never run the installer from an older checkout.

The original installation and recovery instructions are preserved in
[the previous version](https://github.com/0xLeathery/protium/blob/c2091afe/.github/upkeep/CONVERSION.md).
