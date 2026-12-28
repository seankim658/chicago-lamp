# Chicago LAMP site

The website at [chicago-lamp.com](https://chicago-lamp.com), a static SvelteKit build. The guide and the data dictionary are Markdown in `src/content/`. The data page reads `index.json` from the data domain in the browser, so new files need no rebuild. The home page chart shows one fixed day, read when the site is built.

## Running it

You need Node 22 or later and pnpm.

```bash
cd site
pnpm install --frozen-lockfile
pnpm dev
```

The data page works at `localhost:5173`, which the public bucket's CORS policy allows.

The home page map and the recording page's platform list are drawn from CTA's schedule, which can't be kept in the repository. Without them the site shows no map and no platforms. To draw them, download [CTA's schedule zip](https://www.transitchicago.com/downloads/sch_data/google_transit.zip), then run these from the repository root.

```bash
python3 scripts/site_map.py google_transit.zip site/static/map.json
python3 scripts/site_platforms.py google_transit.zip site/static/platforms.json
```

The home page chart's trains come from a published rail events file, which is CTA's data too. To list them, download the file for the date in `scripts/build_site.sh`, then run this from the repository root. It reads Parquet, so it needs `uv` and the workspace.

```bash
curl -O https://data.chicago-lamp.com/rail/events/2026-12-23.parquet
uv run --all-packages python scripts/site_trains.py 2026-12-23.parquet site/static/trains.json
```

## Deploying

Run it from the repository root, with everything committed. It needs `uv` as well as Node and pnpm.

```bash
bash scripts/deploy_site.sh
```

The script draws the map and platform list from CTA's current schedule, lists the chart's trains from the published file, builds the site and uploads it to Cloudflare Pages. `main` goes to the live site, and any other branch to a preview at `<branch>.chicago-lamp.pages.dev`. A preview's data page can read `index.json` only if its address is in the bucket's CORS policy. Deploy again after CTA changes its schedule.

Before the first deployment, log in once and create the project.

```bash
pnpm dlx wrangler@4.172.1 login
pnpm dlx wrangler@4.172.1 pages project create chicago-lamp --production-branch=main
```
