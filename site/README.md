# Chicago LAMP site

The website at [chicago-lamp.com](https://chicago-lamp.com), a static SvelteKit build. The guide and the data dictionary are Markdown in `src/content/`. The data page reads `index.json` from the data domain in the browser, so new files need no rebuild.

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

## Deploying

Run it from the repository root, with everything committed.

```bash
bash scripts/deploy_site.sh
```

The script draws the map and platform list from CTA's current schedule, builds the site and uploads it to Cloudflare Pages. `main` goes to the live site, and any other branch to a preview at `<branch>.chicago-lamp.pages.dev`. A preview's data page can read `index.json` only if its address is in the bucket's CORS policy. Deploy again after CTA changes its schedule.

Before the first deployment, log in once and create the project.

```bash
pnpm dlx wrangler@4.172.1 login
pnpm dlx wrangler@4.172.1 pages project create chicago-lamp --production-branch=main
```
