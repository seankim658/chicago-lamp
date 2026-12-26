# Chicago LAMP

An open archive of observed CTA bus and 'L' train stop events, built from CTA's real-time feeds. It is modelled on the MBTA's LAMP, and many of its columns share LAMP's names. The [data dictionary](site/src/content/data-dictionary.md) says what each one means here, since CTA's data can't always give what the MBTA's does.

- **Site:** [chicago-lamp.com](https://chicago-lamp.com), with the guide to how the data is made.
- **Data:** [data.chicago-lamp.com](https://data.chicago-lamp.com/index.json), one set of Parquet files per service date.
- **Data dictionary:** [chicago-lamp.com/docs/data-dictionary](https://chicago-lamp.com/docs/data-dictionary), every column and how each time was found.

Data used by this project is provided by the Chicago Transit Authority and is subject to CTA's Developer License Agreement. This project is not affiliated with or endorsed by CTA.

## Using the data

Each service date has an events file and a trip coverage file for each mode, under `bus/events/`, `rail/events/`, `bus/trip_coverage/` and `rail/trip_coverage/`. [`index.json`](https://data.chicago-lamp.com/index.json) lists every file with its size, row count and coverage. DuckDB reads the files straight over HTTPS.

```sql
SELECT route_id, count(*) AS stops, median(arrival_delay_seconds) AS median_delay_s
FROM 'https://data.chicago-lamp.com/bus/events/2026-12-18.parquet'
GROUP BY route_id
ORDER BY stops DESC;
```

The site's [data page](https://chicago-lamp.com/data) lists every date.

## How it works

The collector polls CTA's feeds around the clock and saves every response. Nightly stages turn each day into files. The hosted archive keeps the daily files for good, and the responses for 180 days.

| Command          | What it does                                                                      |
| ---------------- | --------------------------------------------------------------------------------- |
| `lamp-collector` | Polls Bus Tracker, Train Tracker and GTFS-Realtime, and uploads every response    |
| `lamp-gtfs`      | Archives each version of CTA's schedule                                           |
| `lamp-compact`   | Packs a day of responses into Parquet, one file per feed                          |
| `lamp-infer`     | Turns positions into stop events, matched to scheduled trips, and counts coverage |
| `lamp-publish`   | Copies each date's files to the public bucket and updates `index.json`            |

## Running it yourself

You need [uv](https://docs.astral.sh/uv/) and CTA keys, which CTA issues separately.

- **Bus Tracker.** Apply under "Developer API" in your [Bus Tracker](https://www.transitchicago.com/developers/bustracker/) account.
- **Train Tracker.** Apply through CTA's [Developer Center](https://www.transitchicago.com/developers/traintracker/).
- **GTFS-Realtime, optional.** Apply with CTA's [GTFS-Realtime form](https://www.transitchicago.com/developers/gtfsrealtimeapply/). Without it, those feeds are skipped.

```bash
uv sync --all-packages
cp .env.example .env
.venv/bin/lamp-collector run
```

The collector writes every response to `LAMP_BUFFER_DIR` until it gets Ctrl-C. Run the installed command rather than `uv run`, which doesn't pass the stop signal on. The other stages read and write an S3-compatible bucket, such as Cloudflare R2. `--help` on any command lists its options. To run everything on a server, follow [deploy/README.md](deploy/README.md).

Run every check before sending a change. A full check also builds the site, which needs `Node 22` and `pnpm`.

```bash
bash scripts/check.sh
```

Some tests replay recorded CTA responses. They are CTA's data, so they stay out of the repository, and those tests skip without them. Put them in `fixtures/` or point `LAMP_FIXTURES_DIR` at them.

## Repository

| Path               | What it holds                                                           |
| ------------------ | ----------------------------------------------------------------------- |
| `packages/stages/` | One package per stage                                                   |
| `packages/shared/` | Storage, schemas and code the stages share                              |
| `site/`            | The website ([site/README.md](site/README.md))                          |
| `deploy/`          | The services and their installer ([deploy/README.md](deploy/README.md)) |
| `scripts/`         | The check script, the site's build and deploy, and fixture tools        |
| `docs/legal/`      | A dated copy of CTA's Developer License Agreement                       |

## Questions

Open an issue on [GitHub](https://github.com/seankim658/chicago-lamp/issues).

## License

The code is MIT, in `LICENSE`. The data is CTA's and carries no open-data license, so the MIT License grants no rights in it.
