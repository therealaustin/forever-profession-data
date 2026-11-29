# Forever Profession Data

Open, community-sourced profession data for **World of Warcraft: Forever**:
recipes, trainers, vendors, reagents and map coordinates, submitted by players
of the [Skillionaire](https://github.com/therealaustin/Skillionaire) addon.

The data is released under **CC0 1.0** (public domain). Any addon, site or tool
may use it, with or without credit.

## What's in here

| Folder        | Contents                                           |
|---------------|----------------------------------------------------|
| `data/`       | JSON files: recipes, trainers, vendors, locations  |
| `schema/`     | JSON Schema each data file must pass               |
| `tools/`      | Validator and merge scripts used by GitHub Actions |

Each fact carries a `confirmations` count. A fact is marked **trusted** once
at least two different contributors have reported it. Only trusted facts ship
in Skillionaire releases.

## How to contribute

1. In game, open Skillionaire and choose **Share my data** (⋯ menu).
2. Copy the export string.
3. Open a [new submission](../../issues/new/choose) and paste it.
4. A bot checks it within a minute. Valid facts are added in a pull request,
   and the bot comments if something was rejected and why.

## Privacy

Exports contain **no character names, realms, guilds or GUIDs**. They hold only
game facts: item, spell, NPC and map IDs, coordinates, skill levels and costs.
Your GitHub username is public on the issue you open.

## Trust and safety

- Submissions are size-limited and parsed as plain data. Nothing is ever run as code.
- IDs are checked against the game's client data, and coordinates must be in range.
- Out-of-range or conflicting values are flagged for review instead of merged.
- The maintainer approves every merge into `main`.

## License

Data: [CC0 1.0 Universal](LICENSE). By submitting, you agree to release your
contribution under CC0.

This project is not affiliated with or endorsed by Blizzard Entertainment.
World of Warcraft is a trademark of Blizzard Entertainment, Inc.
