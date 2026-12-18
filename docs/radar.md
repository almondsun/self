# Radar

Where each tool stands, by the rings in [almighty's method](https://github.com/almondsun/almighty/blob/main/docs/method.md#1-lifecycle-the-radar). Adopt and Trial are what `install` sets up. Everything almighty installs is on [its own Radar](https://github.com/almondsun/almighty/blob/main/docs/radar.md).

## Adopt

| Capability | Tool | Decision |
|---|---|---|
| Module structure, install and update | Claude plugins in a `self` marketplace, at project scope for `~/self`; Omarchy's post-update hook | [0001](decisions/0001-modules-scoped-to-the-folder.md), [0002](decisions/0002-update-through-omarchy.md) |
| Claude Code settings in `~/self` | almighty's, unchanged, by the user's choice against the research's advice | [0003](decisions/0003-privacy.md) |
| How Claude did a task for the person on a site, an app or a tool, kept in `~/self` | `knowhow` | [0005](decisions/0005-knowhow.md) |

## Trial

| Capability | Tool | Decision |
|---|---|---|
| What Claude learns about the person, kept in `~/self` with its sources | `facts`, with one gate failed on record | [0004](decisions/0004-facts.md) |

## Assess

None at the moment.

## Hold

None at the moment.
