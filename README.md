# Forever Profession Data

Open, community-sourced profession data for **World of Warcraft: Forever**:
recipes, trainers, vendors, reagents and map coordinates, submitted by players
of the [Skillionaire](https://github.com/therealaustin/Skillionaire) addon.

The data is released under **CC0 1.0** (public domain). Any addon, site or tool
may use it, with or without credit.

## What's in here

| Path                | Contents                                                        |
|---------------------|-----------------------------------------------------------------|
| `dist/trusted.json` | **The library.** Facts at least two players agree on.           |
| `dist/facts.json`   | Every reported value with its `confirmations` count.            |
| `data/inbox/`       | One cleaned file per submission (`<issue number>.json`).        |
| `tools/`            | The reader, validator and build scripts the GitHub Actions run. |

Each submission is split into small facts, such as an NPC's name, a vendor's
position or what a trainer teaches. A value is **trusted** once at least two
different players reported it and no other value for the same fact has as
many reports. Only trusted facts ship in Skillionaire releases.

### Using the data

`dist/trusted.json` has a `meta` block plus four sections keyed by ID:

- `recipes` (spell ID): `prof`, `product`, `reagents` (`[[itemID, count], ...]`), `learnAt`, `yellow`, `green`, `grey`, `sources`, ...
- `items` (item ID): `vendorBuy`, `vendorSell` (copper) and `sources`
- `npcs` (NPC ID): `name`, `role` (`vendor` or `trainer`), `prof`, `faction`, `position`
- `trainers` (NPC ID): `name`, `prof`, `faction`, `position` and `services` (`recipe`, `skill`, `cost`)

`position` is `[uiMapID, x, y]`, with x and y from 0 to 1 rounded to 1% of the map.
Each `sources` entry has a `type` (`vendor`, `trainer`, `drop`, `gather`, `reputation`, ...)
and the NPC, mob, object or item it comes from.

## How to contribute

1. In game, open Skillionaire and choose **Share my data** (⋯ menu).
2. Copy the export string.
3. Open a [new submission](../../issues/new?template=submit-data.yml) and paste it.
   If GitHub says it's too long, save it as a `.txt` file and drag the file into the box.
4. A bot checks it within a minute and replies. Valid facts are added in a pull
   request, and the bot says why if something was rejected.

Each player can send up to 5 submissions a day.

## Privacy

Exports contain **no character names, realms, guilds or GUIDs**. They hold only
game facts: item, spell, NPC and map IDs, coordinates, skill levels and costs.
Your GitHub username is public on the issue you open. Data files store only a
short hash of your GitHub user ID, so reports from the same person count once.
It keeps logins out of the data, but it isn't secret: user IDs are public.
To have a submission removed, open an issue or comment on yours.

## Trust and safety

- Submissions are size-limited and parsed as plain data. Nothing is ever run as code.
- Every record is rebuilt field by field from a whitelist. Free-text notes and timestamps are dropped.
- Recipe IDs are checked against the game's client data (`tools/known_ids.json`), and values must be in range.
- Conflicting values are never published until one has a clear majority of different players.
- Each submission is its own file, so a bad one can be removed without touching the rest.
- The maintainer approves every merge into `main`.

## Checking submissions (maintainer)

Open **Actions → Audit submissions → Run workflow** whenever you want a check.
It never changes anything; it reports each submission as **OK**, **Review** or
**Suspicious**, on the run's summary page and as a comment on each waiting PR:

- GitHub accounts younger than 30 days are marked for review.
- Exactly the same data from two accounts is suspicious (one person confirming themselves).
- Facts that contradict what other players reported are listed; 20% or more is suspicious.
- Submissions much larger than usual are marked for review.

Choose **open** to check the PRs waiting for you, or **all** to re-check everything
already merged. To reject a submission, close its PR; to remove a merged one,
delete its `data/inbox/<issue>.json` file in a PR.

## License

Data: [CC0 1.0 Universal](LICENSE). By submitting, you agree to release your
contribution under CC0.

This project is not affiliated with or endorsed by Blizzard Entertainment.
World of Warcraft is a trademark of Blizzard Entertainment, Inc.
