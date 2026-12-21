# Running the collector on a server

These steps set up the collector as a systemd service on Ubuntu 24.04, so it starts at boot and restarts whenever it stops. Run them as a user with sudo. Commands that need root say so.

The service keeps code, data and keys in three places, each with its own owner.

| Path                              | What it holds                                                                                  | Owner and mode                       |
| --------------------------------- | ---------------------------------------------------------------------------------------------- | ------------------------------------ |
| `/opt/chicago-lamp`               | This repository and its `.venv`                                                                | Your user. The service only reads it |
| `/var/lib/chicago-lamp`           | The buffer of raw responses and journal rows, the batch stages' state files and the batch lock | `chicago-lamp`, mode 700             |
| `/etc/chicago-lamp/collector.env` | CTA keys, the buffer path, the state files the health check reads and its ping URLs            | root, mode 600                       |
| `/etc/chicago-lamp/uploader.env`  | Object storage keys and the buffer path                                                        | root, mode 600                       |
| `/etc/chicago-lamp/gtfs.env`      | Object storage keys, the GTFS state folder and the batch lock                                  | root, mode 600                       |
| `/etc/chicago-lamp/compact.env`   | Object storage keys, compaction's work folder, its state file and the batch lock               | root, mode 600                       |
| `/etc/chicago-lamp/infer.env`     | Object storage keys, inference's work folder, its state file and the batch lock                | root, mode 600                       |
| `/etc/chicago-lamp/publish.env`   | Keys for both buckets, publishing's state file and the batch lock                              | root, mode 600                       |

Updating the code never touches the data, and each service can read its keys without being able to read the file they come from. The collector never gets the storage keys, and the uploader, the GTFS fetch, compaction, inference and publishing never get the CTA keys.

## 1. Check the clock and time zone data

Poll times come from the system clock, and collection dates are Chicago dates.

```bash
timedatectl
ls /usr/share/zoneinfo/America/Chicago
```

`timedatectl` must show `System clock synchronized: yes` and `NTP service: active`. If the zone file is missing, install it with `sudo apt install tzdata`.

## 2. Install uv

Install the uv version that `pyproject.toml` requires, for your own user.

```bash
curl -LsSf https://astral.sh/uv/0.13.10/install.sh | sh
uv --version
```

If `uv` is not found, open a new shell so `~/.local/bin` is on `PATH`.

## 3. Create the service user

```bash
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin chicago-lamp
```

## 4. Get the code

```bash
sudo install -d -o "$USER" -g "$USER" -m 755 /opt/chicago-lamp
git clone https://github.com/seankim658/chicago-lamp.git /opt/chicago-lamp
```

## 5. Build the environment

This installs the collector, the GTFS fetch, compaction, inference, publishing and what they need to run, without the development tools. It uses Ubuntu's own Python 3.12, and copies every file into `.venv`, so nothing in it points into your home folder.

```bash
cd /opt/chicago-lamp
UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy \
    uv sync --locked --no-dev --package lamp-collector --package lamp-gtfs \
    --package lamp-compact --package lamp-infer --package lamp-publish \
    --no-editable --python /usr/bin/python3.12
sudo -u chicago-lamp /opt/chicago-lamp/.venv/bin/lamp-collector --help
sudo -u chicago-lamp /opt/chicago-lamp/.venv/bin/lamp-gtfs --help
sudo -u chicago-lamp /opt/chicago-lamp/.venv/bin/lamp-compact --help
sudo -u chicago-lamp /opt/chicago-lamp/.venv/bin/lamp-infer --help
sudo -u chicago-lamp /opt/chicago-lamp/.venv/bin/lamp-publish --help
```

The last five commands must each print help text. They prove the service user can run all five. Name all five packages on every `uv sync`, since it removes any package not named.

## 6. Add the keys

```bash
sudo install -d -m 755 /etc/chicago-lamp
sudo install -m 600 -o root -g root deploy/collector.env.example /etc/chicago-lamp/collector.env
sudoedit /etc/chicago-lamp/collector.env
```

Fill in `CTA_BUS_KEY` and `CTA_TRAIN_KEY`. Leave `CTA_GTFSRT_KEY` empty until you have one, and the GTFS-Realtime feeds are skipped. Keys are 16 or more letters and digits, with no quotes or spaces.

## 7. Start the service

```bash
sudo install -m 644 deploy/systemd/chicago-lamp-collector.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now chicago-lamp-collector
```

## 8. Check that it works

```bash
systemctl status chicago-lamp-collector
sudo journalctl -u chicago-lamp-collector -f
```

Within a minute the log shows a line for each feed it polls, the number of bus routes loaded, and then a warning for each call that fails. Ten minutes in, it writes one summary line per feed. Stop following the log with Ctrl-C, which leaves the service running.

The journal stores each line at its level, so `sudo journalctl -u chicago-lamp-collector -p warning` shows only warnings and errors, and `-p err` only errors. The same works for every service in this guide.

Then look at what it saved.

```bash
sudo ls /var/lib/chicago-lamp/buffer/raw
sudo find /var/lib/chicago-lamp/buffer/coverage -name '*.jsonl' | sort | tail -n 1 | xargs sudo tail -n 3
```

The first command lists a folder per feed. The second prints the newest journal rows, which should mostly have `"status":"ok"`.

## 9. Watch the first day

```bash
sudo du -sh /var/lib/chicago-lamp/buffer
df -h /
sudo sh -c 'cat /var/lib/chicago-lamp/buffer/coverage/journal/*/*.jsonl' | grep -vc '"status":"ok"'
```

These show the buffer's size, the free disk space, and how many call attempts were not ok. Once step 11 is done, files leave the buffer about 7 days after their poll, except bus route lists and patterns, which stay for good. So the buffer grows for the first week and then stays about the same size. The health check in step 10 sends an alert when less than 10 GB is left.

## 10. Turn on alerts

Every 2 minutes, a health check reads the buffer and reports to [Healthchecks.io](https://healthchecks.io), which emails you when something is wrong. The check fails when a feed polled every 5 minutes or more often has had no successful poll for 10 minutes, counting a poll of bus vehicles, train positions or GTFS-Realtime vehicle positions that answers ok but lists no vehicles at all as failed, when over 10 percent of such a feed's calls in the 15 minutes before the newest minute failed on both attempts, when a file is still not uploaded 2 hours after it was due, when less than 10 GB of disk is free, or when no GTFS fetch has succeeded in 24 hours. Once step 13 is done, it also fails when no nightly compaction has succeeded in 26 hours, once step 14 is done, when no nightly inference has, and once step 15 is done, when no nightly publishing run has. Until step 11 is done nothing is uploaded, so finish it within 2 hours of starting the collector or expect an alert. Until step 12 is done the GTFS part fails, so do steps 11 and 12 straight after this one. If the reports stop coming, because the server is down or offline, Healthchecks.io emails you too. The free plan is enough.

1. Sign up at Healthchecks.io and add a check named `Chicago LAMP Host`. Set its period to 2 minutes and its grace time to 5 minutes. The Integrations page should list your email address. If it doesn't, add an email integration and turn it on for the check.
2. Copy the check's ping URL into the settings.

   ```bash
   sudoedit /etc/chicago-lamp/collector.env
   ```

   Add the line `LAMP_HEALTH_PING_URL=` followed by the URL, with no quotes. Anyone who has the URL can send reports, so keep it out of the repository, chats and screenshots.

3. Install and start the timer.

   ```bash
   cd /opt/chicago-lamp
   sudo install -m 644 deploy/systemd/chicago-lamp-health.service deploy/systemd/chicago-lamp-health.timer /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now chicago-lamp-health.timer
   ```

4. Run the check once and read what it found.

   ```bash
   sudo systemctl start chicago-lamp-health
   sudo journalctl -u chicago-lamp-health -n 5 --no-pager
   systemctl list-timers chicago-lamp-health.timer --no-pager
   ```

   Once steps 11 and 12 are done, the log must end with `every feed polled successfully in the last 10 minutes, no feed lost over 10 percent of its calls in the last 15 minutes, every file due over 2 hours ago is uploaded, and a GTFS fetch succeeded in the last 24 hours`, and the check on Healthchecks.io must show as up. Before step 12, the only problem it may name is `gtfs: no fetch has succeeded`. The timer list shows when the next run is due.

5. Send a test alert. This marks the check as down without stopping collection, and the next run, at most 2 minutes later, marks it up again.

   ```bash
   sudo sh -c '. /etc/chicago-lamp/collector.env && curl -fsS -m 10 --data-raw "test alert" "$LAMP_HEALTH_PING_URL/fail"'
   ```

   You should get a "down" email within a minute or two, then an "up" email. Never test by stopping the collector, since a gap over 10 minutes is lost data.

6. Optional, but worth doing. Give the GTFS fetch, compaction, inference and publishing checks of their own, so a stage that keeps failing can't hide a new problem. Healthchecks.io sends no new email for a check that is already down, so with one check a GTFS failure you haven't fixed yet would hide a gap in polling. On Healthchecks.io, add four checks named `Chicago LAMP GTFS`, `Chicago LAMP Compact`, `Chicago LAMP Infer` and `Chicago LAMP Publish`, each with a period of 2 minutes and a grace time of 5 minutes, the same as the host's check. Each is told the result every 2 minutes, like the host's check, so its period is not how often the stage runs. Then add their ping URLs to the settings.

   ```bash
   sudoedit /etc/chicago-lamp/collector.env
   ```

   Add the lines `LAMP_GTFS_PING_URL=`, `LAMP_COMPACT_PING_URL=`, `LAMP_INFER_PING_URL=` and `LAMP_PUBLISH_PING_URL=`, each followed by its check's URL, with no quotes. If a URL is not set, that stage's problems go to the host's check, as before. The compaction check hears nothing, and stays marked new on Healthchecks.io, until step 13.6 is done, the inference check until step 14.7 is done, and the publishing check until step 15.6 is done. To test the GTFS check, run step 5's command with `LAMP_GTFS_PING_URL` in place of `LAMP_HEALTH_PING_URL`.

## 11. Upload to object storage

Every 5 minutes, the uploader copies new files from the buffer to the private bucket. It uploads each raw response as soon as it sees it, and each hour's journal file 5 minutes after the hour ends. It never replaces an object that is already there. It deletes a buffered copy once its upload is logged, the copy still matches what was uploaded, and the time in its file name is more than 7 days old. It never deletes bus route lists or patterns, which the collector reads when it starts.

These steps use Cloudflare R2. Any S3-compatible service works the same way.

1. In the Cloudflare dashboard, create an R2 API token for the uploader. Give it Object Read & Write on the private bucket only, and limit it to the server's IPv4 address, which `curl -4 ifconfig.me` prints. Keep the access key ID and secret access key it shows. The secret is shown only once.
2. Add the settings.

   ```bash
   cd /opt/chicago-lamp
   sudo install -m 600 -o root -g root deploy/uploader.env.example /etc/chicago-lamp/uploader.env
   sudoedit /etc/chicago-lamp/uploader.env
   ```

   Fill in the account's endpoint, the private bucket's name and the token's two keys, with no quotes.

3. Install the uploader, without starting it.

   ```bash
   sudo install -m 644 deploy/systemd/chicago-lamp-uploader.service deploy/systemd/chicago-lamp-uploader.timer /etc/systemd/system/
   sudo systemctl daemon-reload
   ```

4. Check that the bucket takes the uploader's writes and never replaces an object. This writes one object under `probe/`, then deletes it, and touches nothing else.

   ```bash
   sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
       --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/uploader.env \
       /opt/chicago-lamp/.venv/bin/python -I /opt/chicago-lamp/scripts/check_storage.py
   ```

   Every line must start with `ok`. If a line says `FAIL` or the command prints an error, stop here and don't start the timer. A rejected key or a wrong endpoint shows as an error on the first write.

5. Start the timer, and the first upload now.

   ```bash
   sudo systemctl enable --now chicago-lamp-uploader.timer
   sudo systemctl start --no-block chicago-lamp-uploader
   ```

   The first run uploads everything collected so far, about 40,000 files a day, so it can take an hour or more. The timer starts no other run until it finishes. Follow its progress by counting uploaded files against buffered files.

   ```bash
   sudo sh -c 'cat /var/lib/chicago-lamp/buffer/uploads/*.jsonl | wc -l'
   sudo find /var/lib/chicago-lamp/buffer/raw /var/lib/chicago-lamp/buffer/coverage/journal -type f | wc -l
   ```

6. When the run finishes, read its summary.

   ```bash
   sudo journalctl -u chicago-lamp-uploader -n 5 --no-pager
   systemctl list-timers chicago-lamp-uploader.timer --no-pager
   ```

   One line reads `uploaded N, already there 0, waiting W, failed 0`. `W` is the current hour's journal file, and sometimes the last hour's, which wait until 5 minutes after their hour. Once files are over 7 days old, lines after it read `deleted N buffered copies in …/`, one per folder.

7. Before the uploader first deletes anything, see what it would delete. Do this again whenever you want to check it. Stop the timer first, so two runs never share the buffer, then make one run that deletes nothing, and start the timer again.

   ```bash
   sudo systemctl stop chicago-lamp-uploader.timer chicago-lamp-uploader
   sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
       --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/uploader.env \
       /opt/chicago-lamp/.venv/bin/lamp-collector upload --no-delete
   sudo systemctl start chicago-lamp-uploader.timer
   ```

   Each `would delete N buffered copies in …/` line names one folder. Every folder named must be a date more than 7 days ago, and none may be under `raw/bus_routes/` or `raw/bus_patterns/`. Until a file is over 7 days old the run prints no such line. If a line is wrong, leave the timer stopped and don't let it delete. Within 2 hours the health check alerts that uploads have stopped, which is expected while you sort it out.

## 12. Archive the GTFS schedule

Every 6 hours, the GTFS fetch asks CTA for its schedule zip. A new version is stored in the private bucket under its SHA-256, and each Chicago date a version is seen on is recorded under `gtfs/seen/`. Each version's files are also written as Parquet tables under `gtfs/tables/{sha256}/`, and every run rebuilds `gtfs/service_dates.parquet`, which says which version each service date uses and which of its services run that day. Later stages read both. When CTA says the zip is unchanged, nothing is downloaded. CTA keeps only its current zip online, so a version missed is lost for good.

1. Add the settings.

   ```bash
   cd /opt/chicago-lamp
   sudo install -m 600 -o root -g root deploy/gtfs.env.example /etc/chicago-lamp/gtfs.env
   sudoedit /etc/chicago-lamp/gtfs.env
   ```

   Fill in the same endpoint, bucket and two token keys as in `uploader.env`, with no quotes.

2. Check that `/etc/chicago-lamp/collector.env` has the line `LAMP_GTFS_STATE_FILE=/var/lib/chicago-lamp/gtfs/fetch-state.json`, which the health check reads. A `collector.env` made before this step existed lacks it, and the health check then exits with status 2.
3. Install the fetch, without starting it.

   ```bash
   sudo install -m 644 deploy/systemd/chicago-lamp-gtfs.service deploy/systemd/chicago-lamp-gtfs.timer /etc/systemd/system/
   sudo systemctl daemon-reload
   ```

4. Check that the bucket takes the fetch's writes, as in step 11.4 but with its own settings.

   ```bash
   sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
       --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/gtfs.env \
       /opt/chicago-lamp/.venv/bin/python -I /opt/chicago-lamp/scripts/check_storage.py
   ```

   Every line must start with `ok`.

5. If you saved a GTFS zip by hand earlier, import it first, with the Chicago date it was downloaded. Otherwise the first fetch records that version with a later first-seen date. This prints a file's Chicago date.

   ```bash
   sudo sh -c "TZ=America/Chicago date -r /path/to/saved.zip +%F"
   ```

   Then import it. The service user must be able to read the file.

   ```bash
   sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
       --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/gtfs.env \
       /opt/chicago-lamp/.venv/bin/lamp-gtfs import /path/to/saved.zip --date YYYY-MM-DD
   ```

   The last line reads `stored a new GTFS version …, recorded as seen on YYYY-MM-DD`, after a line naming the tables it wrote.

6. Start the timer, and the first fetch now.

   ```bash
   sudo systemctl enable --now chicago-lamp-gtfs.timer
   sudo systemctl start chicago-lamp-gtfs
   sudo journalctl -u chicago-lamp-gtfs -n 5 --no-pager
   systemctl list-timers chicago-lamp-gtfs.timer --no-pager
   ```

   The log ends with `stored a new GTFS version … and wrote its tables`, or with `downloaded GTFS version …, already stored` when the zip imported in step 5 is still CTA's current one. Later runs usually end with `GTFS version … is unchanged`.

7. Run the health check once, as in step 10.4. Its log must now end with `… and a GTFS fetch succeeded in the last 24 hours`.

## 13. Compact the archive nightly

Every night at 03:07 Chicago time, compaction turns each of the 3 most recent finished dates into Parquet files in the private bucket. Each date gets its coverage journal under `coverage/`, and one file for each Bus Tracker and Train Tracker feed, and for GTFS-Realtime vehicle positions and trip updates, under `compacted/`. Redoing 3 dates picks up any file uploaded late, and a date with nothing new gets the same files again. A run succeeds only when it writes every file of every date, and once step 6 is done the health check alerts when no run has succeeded for 26 hours.

1. In the Cloudflare dashboard, create an R2 API token for compaction, as in step 11.1. If you made one earlier to try compaction by hand, use that one.
2. Add the settings. If `/etc/chicago-lamp/compact.env` doesn't exist yet, make it from the example.

   ```bash
   cd /opt/chicago-lamp
   sudo install -m 600 -o root -g root deploy/compact.env.example /etc/chicago-lamp/compact.env
   sudoedit /etc/chicago-lamp/compact.env
   ```

   Fill in the same endpoint and bucket as in `uploader.env`, and the token's two keys, with no quotes.

   If the file already exists from trying compaction by hand, open it with `sudoedit /etc/chicago-lamp/compact.env` instead, and make sure it has these two lines, replacing any other `LAMP_COMPACT_WORK_DIR` line.

   ```text
   LAMP_COMPACT_WORK_DIR=/var/tmp
   LAMP_COMPACT_STATE_FILE=/var/lib/chicago-lamp/compact/run-state.json
   ```

   The service gets a private `/var/tmp` that systemd removes when each run ends, so a run that is stopped or killed never leaves its 2 GB of temporary files behind. `/var/lib/chicago-lamp/compact` now holds only the state file. Optionally, remove any temporary folders an earlier run by hand left there.

   ```bash
   sudo sh -c 'rm -rf /var/lib/chicago-lamp/compact/tmp*'
   ```

3. Install compaction, without starting its timer.

   ```bash
   sudo install -m 644 deploy/systemd/chicago-lamp-compact.service deploy/systemd/chicago-lamp-compact.timer /etc/systemd/system/
   sudo systemctl daemon-reload
   ```

4. Run it once now, and follow its log. Pressing Ctrl+C stops following, not the run.

   ```bash
   sudo systemctl start --no-block chicago-lamp-compact
   sudo journalctl -u chicago-lamp-compact -f
   ```

   Three dates take about half an hour. Each date logs one `compacted …` line for each of its seven files, `coverage`, `bus_vehicles`, `train_positions`, `bus_routes`, `bus_patterns`, `gtfsrt_vehicle_positions` and `gtfsrt_trip_updates`. When the run ends, check how it ended and what it recorded.

   ```bash
   systemctl status chicago-lamp-compact --no-pager
   sudo cat /var/lib/chicago-lamp/compact/run-state.json
   ```

   The status shows `status=0/SUCCESS`, and the state file names the three dates. A line saying `could not compact` or `could not write` means that date or file failed. The run then exits with status 1 and records nothing, and a file that failed keeps its earlier version. Exit status 2 means a setting in `/etc/chicago-lamp/compact.env` is wrong. Don't go on to step 5 until a run succeeds.

   Near the end of the log, a `held at most … MB of memory` line shows the most memory the run held. It should be well under the 800 MB cap. systemd's own figure for it can't be relied on, since many versions forget it once the run ends.

5. Start the timer.

   ```bash
   sudo systemctl enable --now chicago-lamp-compact.timer
   systemctl list-timers chicago-lamp-compact.timer --no-pager
   ```

   The timer list shows the next run, at 03:07 Chicago time, written in UTC.

6. Turn on the health check for compaction. Add this line to the health check's settings.

   ```bash
   sudoedit /etc/chicago-lamp/collector.env
   ```

   ```text
   LAMP_COMPACT_STATE_FILE=/var/lib/chicago-lamp/compact/run-state.json
   ```

   Then run the health check once, as in step 10.4. Its log must now end with `… a GTFS fetch succeeded in the last 24 hours, and a nightly compaction succeeded in the last 26 hours`. If you did step 10.6, the `Chicago LAMP Compact` check on Healthchecks.io now shows as up. Do this step only after a run has succeeded, since until then the check fails straight away.

## 14. Infer stop events after each compaction

Each time a nightly compaction succeeds, inference turns the 3 most recent ready service dates into bus stop events and train station events in the private bucket, one file per date under `events/bus/` and `events/rail/`. Beside each bus file it writes the date's trip coverage under `trip_coverage/bus/`, which counts the trips CTA's schedule starts, how many of them a bus journey was matched to and how many CTA's trip updates cancelled, per route, direction and 3-hour block. A date whose trip updates file is missing gets no coverage file, but still gets its events. Beside each rail file it writes the date's arrival windows under `arrival_windows/rail/`, the two train positions either side of each timed arrival, which the station check compares observers' timings with. Step 15 publishes the event and trip coverage files, but arrival windows are never published. A service date is ready once the collection date after it has ended, since its trips can run past midnight. Rail inference also reads the collection date before, to tell a train under way at midnight from one that starts then. Inference has no timer of its own. Compaction starts it, so it always reads the files compaction has just written, and a compaction that fails starts nothing. A run succeeds only when it writes every date, and once step 7 is done the health check alerts when no run has succeeded for 26 hours.

This step also turns on the batch lock. The GTFS fetch, compaction and inference each need a large share of this host's memory, so with the lock on, each waits for any other to finish before it starts, and logs how long it waited. The collector and the uploader never wait for it.

1. In the Cloudflare dashboard, create an R2 API token for inference, as in step 11.1, with Object Read & Write on the private bucket only.
2. Add inference's settings.

   ```bash
   cd /opt/chicago-lamp
   sudo install -m 600 -o root -g root deploy/infer.env.example /etc/chicago-lamp/infer.env
   sudoedit /etc/chicago-lamp/infer.env
   ```

   Fill in the same endpoint and bucket as in `uploader.env`, and the new token's two keys, with no quotes.

3. Turn on the lock for the GTFS fetch and compaction too. Add this line to both `/etc/chicago-lamp/gtfs.env` and `/etc/chicago-lamp/compact.env`.

   ```bash
   sudoedit /etc/chicago-lamp/gtfs.env /etc/chicago-lamp/compact.env
   ```

   ```text
   LAMP_BATCH_LOCK_FILE=/var/lib/chicago-lamp/batch/batch.lock
   ```

   All three must name the same file. Leaving the line out of a stage's settings, or leaving it empty, means that stage never waits.

4. Make the lock's folder, so a run started by hand can take the lock before any service has created it.

   ```bash
   sudo install -d -o chicago-lamp -g chicago-lamp -m 700 /var/lib/chicago-lamp/batch
   ```

5. Install inference, and the GTFS fetch and compaction units again, since they now create the lock's folder and compaction now starts inference.

   ```bash
   sudo install -m 644 deploy/systemd/chicago-lamp-infer.service deploy/systemd/chicago-lamp-gtfs.service \
       deploy/systemd/chicago-lamp-compact.service /etc/systemd/system/
   sudo systemctl daemon-reload
   ```

6. Run inference once now, and follow its log. Pressing Ctrl+C stops following, not the run. Start it more than 15 minutes from a GTFS fetch, at 00:17, 06:17, 12:17 and 18:17 UTC, and outside 03:00 to 04:00 Chicago time, when compaction runs. Otherwise it only waits for the lock, and you would be watching the wait.

   ```bash
   sudo systemctl start --no-block chicago-lamp-infer
   sudo journalctl -u chicago-lamp-infer -f
   ```

   Each date logs what it found, a `… scheduled bus trips seen` line with its trip coverage, then one `inferred … rows into` line for each of `events/bus/…`, `trip_coverage/bus/…`, `events/rail/…` and `arrival_windows/rail/…`. When the run ends, check how it ended and what it recorded.

   ```bash
   systemctl status chicago-lamp-infer --no-pager
   sudo cat /var/lib/chicago-lamp/infer/run-state.json
   ```

   The status shows `status=0/SUCCESS`, and the state file names the three dates. A line saying `could not gather` names a date and mode whose inputs couldn't be read, and why, and that mode's files for the date keep their earlier versions. A line saying `could not write` names one file that failed, which keeps its earlier version. Either way the run then exits with status 1 and records nothing. A date whose events break an event rule fails as a file that couldn't be written, and its log names the rule and three examples. Exit status 2 means a setting in `/etc/chicago-lamp/infer.env` is wrong, or the lock's folder from step 4 is missing. Don't go on to step 7 until a run succeeds.

7. Turn on the health check for inference. Add this line to the health check's settings.

   ```bash
   sudoedit /etc/chicago-lamp/collector.env
   ```

   ```text
   LAMP_INFER_STATE_FILE=/var/lib/chicago-lamp/infer/run-state.json
   ```

   Then run the health check once, as in step 10.4. Its log must now end with `… a nightly compaction succeeded in the last 26 hours, and a nightly inference succeeded in the last 26 hours`. If you did step 10.6, the `Chicago LAMP Infer` check on Healthchecks.io now shows as up. Do this step only after a run has succeeded, since until then the check fails straight away.

From now on, `journalctl -u chicago-lamp-infer` shows inference's run after each nightly compaction. A run that had to wait for the lock logs `waited … s for the batch lock`.

## 15. Publish after each inference

Each time a nightly inference succeeds, publishing copies the 3 most recent service dates' event and trip coverage files, unchanged, from the private bucket to the root of the public bucket, under `bus/events/`, `rail/events/` and `bus/trip_coverage/`. It reads each file first, and never publishes one it can't read. It then updates the manifest, `index.json`, which lists every published file with its row count, size, pipeline version and when it was written, and each event file's coverage of every feed it was built from. Beside it, it writes `NOTICE.txt`, which says the data is CTA's. Arrival windows are never published. Publishing has no timer of its own. Inference starts it, so it always copies the files inference has just written, and an inference that fails starts nothing. A run succeeds only when it publishes every file, works out every coverage and writes the manifest, and once step 6 is done the health check alerts when no run has succeeded for 26 hours.

Publishing uses two R2 API tokens. One can only read the private bucket, so publishing can never change raw or compacted data. The other can write only the public bucket.

1. In the Cloudflare dashboard, create two R2 API tokens for publishing, each limited to the server's IPv4 address as in step 11.1. Give the first Object Read only on the private bucket only. Give the second Object Read & Write on the public bucket only, which also lets publishing read the manifest back. Keep both pairs of keys.
2. Add publishing's settings.

   ```bash
   cd /opt/chicago-lamp
   sudo install -m 600 -o root -g root deploy/publish.env.example /etc/chicago-lamp/publish.env
   sudoedit /etc/chicago-lamp/publish.env
   ```

   Fill in the same endpoint and private bucket as in `uploader.env`, the read-only token's keys as `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, the public bucket's name, and the second token's keys as `LAMP_PUBLIC_ACCESS_KEY_ID` and `LAMP_PUBLIC_SECRET_ACCESS_KEY`, with no quotes.

3. Check that publishing is installed. A server set up before publishing existed gets it from the `uv sync` under [Updating](#updating), which names it.

   ```bash
   sudo -u chicago-lamp /opt/chicago-lamp/.venv/bin/lamp-publish --help
   ```

4. Install publishing, and the inference unit again, since inference now starts publishing.

   ```bash
   sudo install -m 644 deploy/systemd/chicago-lamp-publish.service deploy/systemd/chicago-lamp-infer.service \
       /etc/systemd/system/
   sudo systemctl daemon-reload
   ```

   From now on, starting inference by hand with `systemctl`, as in step 14.6, also starts publishing when it succeeds.

5. Run publishing once now, and follow its log. Pressing Ctrl+C stops following, not the run. As in step 14.6, start it more than 15 minutes from a GTFS fetch and outside 03:00 to 04:00 Chicago time.

   ```bash
   sudo systemctl start --no-block chicago-lamp-publish
   sudo journalctl -u chicago-lamp-publish -f
   ```

   Each date logs a `published … bytes, … rows, pipeline version …` line for each of its three files, then each feed's coverage of the date for bus and for rail. The run ends with `wrote index.json, listing … files, and NOTICE.txt`. When the run ends, check how it ended and what it recorded.

   ```bash
   systemctl status chicago-lamp-publish --no-pager
   sudo cat /var/lib/chicago-lamp/publish/run-state.json
   ```

   The status shows `status=0/SUCCESS`, and the state file names the three dates. A line saying `is not in the private bucket` names a file whose date hasn't been inferred, so infer it. A line saying `did not publish` names a private file that can't be read, and why. A line saying `could not work out the … coverage` names a date and mode whose coverage logs can't be read, and that date's event file is listed without coverage. Any of these leaves the file's earlier public copy and manifest entry in place, and the run exits with status 1 and records nothing. A line saying `could not read index.json` means the run published nothing, so rebuild the manifest as in [Rebuilding the manifest](#rebuilding-the-manifest). Exit status 2 means a setting in `/etc/chicago-lamp/publish.env` is wrong, such as a missing key or a public bucket that names the private one. Don't go on to step 6 until a run succeeds.

6. Turn on the health check for publishing. Add this line to the health check's settings.

   ```bash
   sudoedit /etc/chicago-lamp/collector.env
   ```

   ```text
   LAMP_PUBLISH_STATE_FILE=/var/lib/chicago-lamp/publish/run-state.json
   ```

   Then run the health check once, as in step 10.4. Its log must now end with `… a nightly inference succeeded in the last 26 hours, and a nightly publishing run succeeded in the last 26 hours`. If you did step 10.6, the `Chicago LAMP Publish` check on Healthchecks.io now shows as up. Do this step only after a run has succeeded, since until then the check fails straight away.

From now on, `journalctl -u chicago-lamp-publish` shows publishing's run after each nightly inference. Only the 3 most recent dates are published each night, so publish older dates as in [Redoing older dates](#redoing-older-dates).

## Updating

```bash
sudo systemctl stop chicago-lamp-uploader.timer chicago-lamp-uploader \
    chicago-lamp-gtfs.timer chicago-lamp-gtfs \
    chicago-lamp-compact.timer chicago-lamp-compact chicago-lamp-infer chicago-lamp-publish
cd /opt/chicago-lamp
git pull
UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy \
    uv sync --locked --no-dev --package lamp-collector --package lamp-gtfs \
    --package lamp-compact --package lamp-infer --package lamp-publish \
    --no-editable --python /usr/bin/python3.12 \
    --reinstall-package lamp-collector --reinstall-package lamp-gtfs \
    --reinstall-package lamp-compact --reinstall-package lamp-infer \
    --reinstall-package lamp-publish --reinstall-package lamp-duck \
    --reinstall-package lamp-schemas --reinstall-package lamp-storage \
    --reinstall-package lamp-batch
sudo systemctl start chicago-lamp-uploader.timer chicago-lamp-gtfs.timer \
    chicago-lamp-compact.timer
sudo systemctl restart chicago-lamp-collector
```

The project's own packages keep version 0.0.0, so without `--reinstall-package` uv sees them as already installed and keeps the old code. The `uv sync` output must list all nine packages with a `~` in front, or a `+` for one installed for the first time.

A run keeps the code it started with, and an upload run can go on for hours, so the first line stops the uploader, the GTFS fetch, compaction, inference, publishing and their timers until the new code is in place. Inference and publishing have no timers, since the stage before each starts it. Stopping any of them mid-run loses nothing, since the next run carries on where it stopped, or redoes the same dates. Skip the uploader lines until step 11 is done, the GTFS lines until step 12 is done, the compaction lines until step 13 is done, `chicago-lamp-infer` until step 14 is done, and `chicago-lamp-publish` until step 15 is done.

A restart misses a poll or two of each feed, so update only when there is something to ship. If a unit file changed, install it again as in step 7, 10, 11, 12, 13, 14 or 15 and run `sudo systemctl daemon-reload` before restarting. The health check, the uploader, the GTFS fetch, compaction, inference and publishing run the new code on their next run, with nothing to restart. When only their code changed, skip restarting the collector.

### Writing tables for older GTFS versions

A fetch writes the tables of the version it sees, and builds the service date map from every version's tables. Versions stored before the fetch wrote tables, and any whose tables failed, get them from this command, which then rebuilds the map. Run it once after the update that adds tables, before the next fetch, since until then every fetch fails with `has no tables`. It skips every version that already has them, so running it again is safe.

```bash
sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
    --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/gtfs.env \
    -p PrivateTmp=yes -p MemoryMax=768M -p Nice=10 -p IOSchedulingClass=idle \
    /opt/chicago-lamp/.venv/bin/lamp-gtfs tables
```

It prints a `wrote GTFS version … as tables` line for each version it writes, then `checked N GTFS versions, 0 failed` and `mapped N service dates to N GTFS versions`. Each version takes a minute or two. Don't run it within 15 minutes of a GTFS fetch, at 00:17, 06:17, 12:17 or 18:17 UTC.

### Redoing older dates

The nightly runs redo only the last 3 dates. When an update changes what compaction or inference writes, redo each older date by hand, so every date's files have the same columns. Run these on the server, giving `--date` once for each date. Compact a date before inferring it, since inference reads what compaction wrote.

```bash
sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
    --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/compact.env \
    -p PrivateTmp=yes -p MemoryMax=800M -p Nice=10 -p IOSchedulingClass=idle \
    /opt/chicago-lamp/.venv/bin/lamp-compact run --date YYYY-MM-DD
```

It prints one `compacted …` line for each of the date's seven files, then its `held at most` line. Each date takes a few minutes.

```bash
sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
    --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/infer.env \
    -p PrivateTmp=yes -p MemoryMax=800M -p Nice=10 -p IOSchedulingClass=idle \
    /opt/chicago-lamp/.venv/bin/lamp-infer run --date YYYY-MM-DD
```

It prints what each date found, then one `inferred … rows into` line for each of `events/bus/…`, `trip_coverage/bus/…`, `events/rail/…` and `arrival_windows/rail/…`. A service date can be inferred once the collection date after it has ended in Chicago. The archive's first collection date has no date before it, so it gets bus files but no rail files. Its run logs `could not gather rail inputs` and exits with status 1, which is expected.

Once step 15 is done, publish each date after inferring it, so the public bucket and its manifest carry the new files.

```bash
sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
    --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/publish.env \
    -p PrivateTmp=yes -p MemoryMax=800M -p Nice=10 -p IOSchedulingClass=idle \
    /opt/chicago-lamp/.venv/bin/lamp-publish run --date YYYY-MM-DD
```

It prints the same lines as step 15.5. The archive's first date has no rail files to publish, so its run logs `is not in the private bucket` for its rail events and exits with status 1, which is expected.

They run with the same memory cap and priority as the nightly runs, and once step 14 is done they wait for the batch lock like them. Even so, start them when neither a nightly run nor a GTFS fetch is due: not within 15 minutes of 00:17, 06:17, 12:17 or 18:17 UTC, and not between 03:00 and 04:00 Chicago time. Otherwise the nightly run waits for yours. A run with `--date` never records a success, so it can't clear or cause an alert.

### Rebuilding the manifest

A publishing run that can't read `index.json`, because it is damaged or was written by a newer version, publishes nothing and logs `could not read index.json`. This command replaces the manifest with one built from every file in the public bucket. It reads each file again for its rows and pipeline version, takes its written time from the bucket, and works out each event file's coverage again, so it takes longer the larger the archive grows.

```bash
sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
    --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/publish.env \
    -p PrivateTmp=yes -p MemoryMax=800M -p Nice=10 -p IOSchedulingClass=idle \
    /opt/chicago-lamp/.venv/bin/lamp-publish rebuild-manifest
```

It ends with `wrote index.json, listing … files, and NOTICE.txt`. A line saying `left … out of the manifest` names a file it couldn't read, or a key in the bucket that isn't a published file. A file it couldn't read, or an event file whose coverage it couldn't work out, makes it exit with status 1. It waits for the batch lock and records no success, so the next nightly run publishes as usual.

### Checking rail times against observers' timings

The station check compares a CSV of arrivals that observers recorded on platforms with the rail events and arrival windows in the private bucket. Every observation's service date must be inferred first, and so must the date before it, since a trip can run past midnight. Copy the file to the server, then put it where the `chicago-lamp` user can read it.

```bash
sudo install -o chicago-lamp -g chicago-lamp -m 600 observations.csv /var/lib/chicago-lamp/observations.csv
sudo systemd-run --quiet --wait --pipe --uid=chicago-lamp --gid=chicago-lamp \
    --working-directory=/var/lib/chicago-lamp -p EnvironmentFile=/etc/chicago-lamp/infer.env \
    -p PrivateTmp=yes -p MemoryMax=800M -p Nice=10 -p IOSchedulingClass=idle \
    /opt/chicago-lamp/.venv/bin/lamp-infer compare --observations /var/lib/chicago-lamp/observations.csv
```

It prints how many observations passed, failed, matched no event, matched an untimed event and matched an event with no window, the median and 90th percentile difference from the matched arrival times, and whether the check passes. It also prints the longest wait between a phone's clock check and a tap. A wait of hours means that phone recorded offline for a long time, so its times may have drifted. It only reads, so it doesn't wait for the batch lock. Exit status 2 means the CSV isn't valid, and the message names the line and column. Exit status 1 means a rail file is missing, and the message names it, so infer that date and run the check again.

## When something goes wrong

- **The service stopped and stays stopped.** Its settings are missing or malformed. `sudo journalctl -u chicago-lamp-collector -n 20 --no-pager` names the setting, never its value. Fix `/etc/chicago-lamp/collector.env`, then run `sudo systemctl restart chicago-lamp-collector`.
- **The service keeps restarting.** A feed's thread died, or it can't start at all. The log line before each start says why. It restarts every 5 seconds and never gives up.
- **Stopping takes a while.** Polls in progress finish first, which takes up to about 20 seconds.
- **An alert says a feed has no successful poll.** Run `sudo journalctl -u chicago-lamp-collector --since '-20min' --no-pager` and look at the warnings for that feed. If the collector is running and every call fails, CTA's side or the key is the likely cause.
- **An alert says a feed lost over 10 percent of its calls.** Polls still get through, but some of their calls keep failing, so those routes have gaps. The alert names the feed and how many calls were lost. Run `sudo journalctl -u chicago-lamp-collector --since '-20min' --no-pager` and read the warnings for that feed. Refused connections, TLS handshake timeouts, HTTP 500s and CTA's own error messages mean the trouble is on CTA's side. Nothing can be done about it, and the data it lost can't be recovered, so note the date and time. Errors on this server's side, such as failed DNS lookups or no network, need fixing. The alert clears once the window has 10 percent or fewer lost calls, at most about 15 minutes after the trouble ends. When a feed has no successful poll at all, only that alert is shown.
- **An alert says the check is down, with no failure message.** The reports stopped. Check that the server is up, then run `systemctl status chicago-lamp-health.timer` and `sudo journalctl -u chicago-lamp-health -n 20 --no-pager`. Exit status 3 means the report could not reach Healthchecks.io, and exit status 2 means a setting is wrong, often the ping URL, which must start with `https://`.
- **An alert says files have waited over 2 hours to upload.** The uploader has stopped or keeps failing. Run `systemctl list-timers chicago-lamp-uploader.timer --no-pager` to check its timer is on, then read the uploader's log as in the next item. The alert names the oldest file waiting. Once the uploader catches up, the next check clears it.
- **An alert says no GTFS fetch has succeeded.** The fetch has failed for 24 hours, or its timer is off. Run `systemctl list-timers chicago-lamp-gtfs.timer --no-pager` to check the timer, then `sudo journalctl -u chicago-lamp-gtfs -n 20 --no-pager` to see why. `answered HTTP` means CTA's server refused, and `not a zip` or `lacks` means CTA sent something other than a GTFS zip, so nothing was stored. `can't be read as GTFS CSV` means the zip was stored and its sighting recorded, but one of its files couldn't be made into a table, so later stages can't use that version until the code handles the file. `has no tables` means a version stored earlier lacks its tables, and the command in "Writing tables for older GTFS versions" fixes it. A message naming a service and its dates means CTA's calendar has a date the code can't read, and the map keeps its last good version until the code handles it. Exit status 2 means a setting in `/etc/chicago-lamp/gtfs.env` is wrong. Once a fetch succeeds, the next check clears it. CTA keeps only its current zip online, so fix this within days.
- **An alert says no nightly compaction has succeeded.** Last night's run failed, or the timer is off. Run `systemctl list-timers chicago-lamp-compact.timer --no-pager` to check the timer, then `sudo journalctl -u chicago-lamp-compact --since '-1day' --no-pager` to see why. Each `could not compact` or `could not write` line names the date and file that failed, and why. A missing raw file, or a field CTA sent with an unexpected type, fails that file until it's fixed. Raw files are never changed, so once the cause is fixed, run `sudo systemctl start chicago-lamp-compact` to redo the last 3 dates, and the next check clears the alert. Redoing a date with `--date`, as in "Redoing older dates", never clears the alert. A log line saying the run was killed by the OOM killer means it hit its 800 MB cap, so lower `LAMP_COMPACT_MEMORY_LIMIT_MB` in `/etc/chicago-lamp/compact.env`. A killed run never logs its `held at most` line, so compare the cap with the line from earlier nights.
- **An alert says no nightly publishing run has succeeded.** Publishing failed, or inference failed and so never started it. Run `sudo journalctl -u chicago-lamp-infer -u chicago-lamp-publish --since '-1day' --no-pager` to see which. Step 15.5 says what each of publishing's error lines means. Once the cause is fixed, run `sudo systemctl start chicago-lamp-publish` to publish the last 3 dates, and the next check clears the alert.
- **The uploader failed.** `systemctl status chicago-lamp-uploader` shows the last run, and `sudo journalctl -u chicago-lamp-uploader -n 20 --no-pager` says why. Files that failed stay in the buffer, and the next run tries them again. Exit status 2 means a setting in `/etc/chicago-lamp/uploader.env` is wrong. `stopped after 3 failed uploads in a row` means the bucket can't be reached, often because the server's IP address changed and the token no longer allows it. `a different object already exists` means the bucket holds another file under the same name. The uploader never replaces it, so compare the two before deciding what to do. `no longer matches its logged upload` means a buffered copy changed after it was uploaded. The uploader keeps that copy and fails every run until it's dealt with. The bucket holds the copy that was uploaded, so compare the two, and once you're sure the bucket's copy is right, delete the buffered one by hand with `sudo rm`.
