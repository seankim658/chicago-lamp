# Chicago LAMP

Chicago LAMP is an open-source archive of observed CTA bus and 'L' train stop events. It polls CTA's public real-time feeds, keeps every raw response, and turns them into daily Parquet files of arrivals, departures and travel times. It is modelled on the MBTA's LAMP, and its published files follow LAMP's column names where CTA data allows.

Data used by this project is provided by the Chicago Transit Authority and is subject to CTA's Developer License Agreement. This project is not affiliated with or endorsed by CTA.

## Layout

The repository is a uv workspace. Each package lives at `packages/<layer>/<name>`, and its layer decides what it may import.

| Layer    | Packages                                                                    | May import             |
| -------- | --------------------------------------------------------------------------- | ---------------------- |
| `shared` | `lamp-storage`, `lamp-schemas`, `lamp-duck`, `lamp-batch`                   | Nothing in the repo    |
| `stages` | `lamp-collector`, `lamp-compact`, `lamp-gtfs`, `lamp-infer`, `lamp-publish` | Only `shared` packages |

Packages in the same layer never import each other. The check script enforces this.

The website lives in `site/`. It is a static SvelteKit site that renders the guide and the data dictionary, whose Markdown sources live in `site/src/content/`.

The home page map is drawn from CTA's schedule, which can't be kept in this repository, so the website's build draws it. `bash scripts/build_site.sh` builds the site. It downloads CTA's current schedule and writes the map to `site/static/map.json` before building. The site shows no map when that file is missing. To see the map locally, download [CTA's schedule zip](https://www.transitchicago.com/downloads/sch_data/google_transit.zip) and draw it yourself.

```bash
python3 scripts/site_map.py google_transit.zip site/static/map.json
```

`bash scripts/deploy_site.sh` builds the site and uploads it to Cloudflare Pages. The current branch decides where it goes. `main` is the live site, and any other branch gets a preview at `<branch>.chicago-lamp.pages.dev`. It deploys only a clean checkout, so every deployment matches a commit. Before the first deployment, log in once and create the project.

```bash
pnpm dlx wrangler@4.172.1 login
pnpm dlx wrangler@4.172.1 pages project create chicago-lamp --production-branch=main
```

The map and the platform list come from CTA's schedule on the day of each deployment, so deploy again after CTA changes its schedule.

## Getting CTA keys

The collector needs two keys, and CTA issues them separately. A third is optional.

1. **Bus Tracker key.** Create an account on CTA Bus Tracker, then apply under "Developer API" in your account. See [CTA's Bus Tracker developer page](https://www.transitchicago.com/developers/bustracker/).
2. **Train Tracker key.** Apply through [CTA's Developer Center](https://www.transitchicago.com/developers/traintracker/).
3. **GTFS-Realtime key (optional).** Apply with [CTA's GTFS-Realtime form](https://www.transitchicago.com/developers/gtfsrealtimeapply/), and CTA emails the key. The Train Tracker key is rejected by the [GTFS-Realtime feeds](https://transitdata.transitchicago.com/). Without `CTA_GTFSRT_KEY` those feeds are skipped.

By default CTA allows 100,000 calls a day on a Bus Tracker key and 50,000 on a Train Tracker key. CTA publishes no limit for a GTFS-Realtime key, and the collector makes about 1,800 calls a day with one. Copy `.env.example` to `.env` and fill in the keys.

## Running the collector

With `.env` filled in, start the collector from the folder that holds it.

```bash
.venv/bin/lamp-collector run
```

It polls every feed until it gets SIGINT or SIGTERM, and writes each response and its coverage row under `LAMP_BUFFER_DIR`. Run the installed command rather than `uv run lamp-collector`, because `uv run` doesn't pass a stop signal on, so the collector can't finish its current polls.

To run it as a service on a server, follow [deploy/README.md](deploy/README.md).

## Development

Install [uv](https://docs.astral.sh/uv/), then set up the workspace.

```bash
uv lock
uv sync --all-packages
```

A full check also builds the website in `site/`, which needs Node 22 and [pnpm](https://pnpm.io/).

```bash
cd site && pnpm install
```

Run every check before you push. It runs linting, formatting, type checking, dependency checks, import rules and tests, for the Python packages and for the website, and it never changes a file.

```bash
bash scripts/check.sh            # everything
bash scripts/check.sh --packages lamp-collector   # faster, but not a full check
bash scripts/check.sh --help     # what each option does
```

CI runs the same script on every push and pull request.

### Recorded CTA responses

Some tests run on real CTA responses. These are CTA's data, so they never enter the repository. Without them those tests skip, and the check prints how many skipped and why.

To run them, put the recorded responses in `fixtures/` at the repository root, which git ignores, or point `LAMP_FIXTURES_DIR` at another folder.

## License

The code is released under the MIT License, in `LICENSE`. The license covers the code only. The data is CTA's, is subject to CTA's Developer License Agreement, and carries no open-data license, so the MIT License grants no rights in it. A dated copy of the agreement is in `docs/legal/`.
