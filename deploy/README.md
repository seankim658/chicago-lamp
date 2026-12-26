# Running Chicago LAMP on a server

These files run Chicago LAMP on Ubuntu 24.04 with systemd. Every service runs as a `chicago-lamp` user that can read the code but not change it. The batch stages run one at a time, at low priority, under memory caps, so they never crowd out the collector.

| Service                  | When it runs                                                                      |
| ------------------------ | --------------------------------------------------------------------------------- |
| `chicago-lamp-collector` | All the time. It restarts whenever it stops                                       |
| `chicago-lamp-uploader`  | Every 5 minutes. It copies new responses to the private bucket                    |
| `chicago-lamp-gtfs`      | Every 6 hours. It archives CTA's schedule when it changes                         |
| `chicago-lamp-compact`   | 03:07 Chicago time. It packs the last 3 days, then starts inference               |
| `chicago-lamp-infer`     | After each compaction that succeeds. It builds the events, then starts publishing |
| `chicago-lamp-publish`   | After each inference that succeeds. It copies the files to the public bucket      |
| `chicago-lamp-health`    | Every 2 minutes. It reports to Healthchecks.io, which emails you about problems   |

## First install

1. Install [uv](https://docs.astral.sh/uv/) 0.13 where root can run it.

   ```bash
   curl -LsSf https://astral.sh/uv/0.13.10/install.sh | sh
   sudo ln -s "$(command -v uv)" /usr/local/bin/uv
   ```

2. Clone the repository to `/opt/chicago-lamp`, owned by you.

   ```bash
   sudo install -d -o "$USER" -g "$USER" -m 755 /opt/chicago-lamp
   git clone https://github.com/seankim658/chicago-lamp.git /opt/chicago-lamp
   ```

3. Run the installer. The first run creates the `chicago-lamp` user and writes one settings file per service to `/etc/chicago-lamp/`. Then it stops.

   ```bash
   cd /opt/chicago-lamp
   sudo bash deploy/install.sh
   ```

4. Fill in each file with `sudoedit`, with no quotes around values. The [README](../README.md#running-it-yourself) says where to get the CTA keys. Give each service its own R2 API token, limited to the server's IPv4 address.

   | File            | What it needs                                  | R2 token access                                                       |
   | --------------- | ---------------------------------------------- | --------------------------------------------------------------------- |
   | `collector.env` | CTA keys and Healthchecks.io ping URLs         | None                                                                  |
   | `uploader.env`  | Storage endpoint, private bucket and token     | Read and write, private bucket                                        |
   | `gtfs.env`      | The same                                       | Read and write, private bucket                                        |
   | `compact.env`   | The same                                       | Read and write, private bucket                                        |
   | `infer.env`     | The same                                       | Read and write, private bucket                                        |
   | `publish.env`   | Storage endpoint, both buckets and both tokens | Read only on the private bucket, and read and write on the public one |

   On Healthchecks.io, add a check for the host and one each for the GTFS fetch, compaction, inference and publishing, each with a period of 2 minutes and a grace time of 5 minutes. Put their ping URLs in `collector.env` as `LAMP_HEALTH_PING_URL`, `LAMP_GTFS_PING_URL`, `LAMP_COMPACT_PING_URL`, `LAMP_INFER_PING_URL` and `LAMP_PUBLISH_PING_URL`. A stage without its own URL reports to the host's check.

5. Run the installer again. It builds the environment, installs the units, starts the timers and starts the collector.

   ```bash
   sudo bash deploy/install.sh
   ```

6. Watch the collector start.

   ```bash
   sudo journalctl -u chicago-lamp-collector -f
   ```

   Within a minute it logs a line for each feed it polls. Ten minutes in, it logs a summary per feed.

7. After the first night's publishing run succeeds, turn on the nightly stages' alerts. Add these lines to `collector.env`.

   ```text
   LAMP_COMPACT_STATE_FILE=/var/lib/chicago-lamp/compact/run-state.json
   LAMP_INFER_STATE_FILE=/var/lib/chicago-lamp/infer/run-state.json
   LAMP_PUBLISH_STATE_FILE=/var/lib/chicago-lamp/publish/run-state.json
   ```

## Making the data public

In the Cloudflare dashboard, open the public bucket's settings.

1. Connect a custom domain, such as `data.chicago-lamp.com`, and turn off the `r2.dev` address.
2. Add a CORS policy, so the website's data page can read `index.json` from the browser.

   ```json
   [
     {
       "AllowedOrigins": ["https://chicago-lamp.com", "http://localhost:5173"],
       "AllowedMethods": ["GET", "HEAD"]
     }
   ]
   ```

Publishing sets each file's cache headers itself, so no cache rule is needed.

## Deleting old responses

Raw responses are most of what the private bucket gains each day. Lifecycle rules in the bucket delete them 180 days after upload, once compaction has long since packed them. Without the rules nothing is ever deleted, and everything still works.

Add one rule for each feed that compaction packs. Run this on your own computer, with your private bucket's name in the first line.

```bash
BUCKET=your-private-bucket
pnpm dlx wrangler@4.172.1 login
for feed in bus_vehicles bus_routes bus_patterns train_positions gtfsrt_vehicle_positions gtfsrt_trip_updates; do
  pnpm dlx wrangler@4.172.1 r2 bucket lifecycle add "$BUCKET" "expire-$feed" "raw/$feed/" --expire-days 180
done
pnpm dlx wrangler@4.172.1 r2 bucket lifecycle list "$BUCKET"
```

Read the list before you leave it. Deleted files can't be brought back, so it should show those six prefixes and no other rule that expires objects.

- **Never add a rule for `raw/` alone.** It would also delete `raw/gtfsrt_service_alerts/`. Service alerts aren't compacted, so those files are the only copy.
- **Never add a rule for `coverage/` or `coverage/journal/`.** Publishing reads the daily coverage files. Compaction builds a date from the journal files it finds, so compacting a date with part of its journal gone would replace whole files with shorter ones and report success.
- **Fix a failed compaction before its responses expire.** The rules don't check that a date was compacted.

## When something fails

- **A service stops and stays stopped.** A setting is missing or malformed. Its log names the setting, never its value. Exit status 2 means a setting is wrong.
- **An alert names a feed or a stage.** Read that service's log, such as `sudo journalctl -u chicago-lamp-compact --since -1day --no-pager`. Its error lines name the date, file or call that failed.
- **`AccessDenied`.** The token doesn't cover the bucket, or its IP filter leaves out the server.

Never test alerts by stopping the collector. A gap of more than 10 minutes is lost data.

## Running a stage now

Starting compaction also starts inference and publishing after it.

```bash
sudo systemctl start chicago-lamp-compact
```

`deploy/run.sh` runs any other command of a stage the way its service would. When publishing logs `could not read index.json`, rebuild the manifest from the published files.

```bash
sudo bash deploy/run.sh publish rebuild-manifest
```

`--help` after a stage's name lists its commands.

## Updating

```bash
cd /opt/chicago-lamp
git pull --ff-only
sudo bash deploy/install.sh
```

The installer refuses while a batch run is under way, so run it outside the nightly runs, which start at 03:07 Chicago time. It restarts the collector, which misses a poll or two, so update only when there is something to ship. If an update adds a settings file, the installer writes it and stops. Fill it in, then run the installer again.

## Rebuilding dates

Each night rebuilds only the last 3 dates. After an update that changes what a stage writes, rebuild the older dates too.

```bash
sudo bash deploy/rebuild.sh 2026-12-11..2026-12-20
sudo bash deploy/rebuild.sh --from infer 2026-12-14 2026-12-18
```

`--from infer` or `--from publish` skips the stages before it. Use `--from infer` for dates over 180 days old if you [delete old responses](#deleting-old-responses), since compaction can't read them again. The rebuild runs in the background and waits for the nightly runs. It stops at the first stage that fails, and a date that fails keeps its earlier files.

```bash
sudo journalctl -u chicago-lamp-rebuild -f
```
