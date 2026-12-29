<script>
	import StepList from '#lib/docs/StepList.svelte';
	import TrainArrivalFigure from '#lib/docs/figures/TrainArrivalFigure.svelte';
	import TrainHeadwayFigure from '#lib/docs/figures/TrainHeadwayFigure.svelte';
</script>

# Train arrivals

Each night, one service date of train reports is converted into one file of rail events, with one row per trip per station. A report is one position given by Train Tracker for one train.

<StepList />

## 1. Read the day's reports

A trip's service date is the Chicago date of its first report, because CTA's rail schedule starts each day at midnight. Reports are read from the day before, the day itself and the day after, so trips that cross midnight are complete. Duplicates are removed.

Times come from the timestamp on each report, not from the poll. Reports are often several seconds old when polled.

Reports without a line, run number, time or next station are excluded.

## 2. Split runs into trips

Train Tracker identifies a train by its line and run number. A run covers part of a day, so each run is split into trips from one end of the line to the other. A new trip starts when:

- the destination changes
- more than 30 minutes pass between reports
- the run returns to a platform it left two or more stations earlier, because Train Tracker can move a run number to another train

Brown, Orange, Pink and Purple Line Express trips to the Loop and back are one trip, as in CTA's schedule. Their destination changes from "Loop" partway, and that change does not start a new trip. A change in Train Tracker's direction flag does not start one either, because the flag can change while the destination stays the same.

## 3. Find each arrival

Train Tracker reports the next station for each train. When the next station changes, the train has arrived at the station named before the change. The arrival time is halfway between the reports before and after the change. The error is up to half the gap between them, which is at most 1 minute.

<TrainArrivalFigure />

The time is null when:

- **The reports are more than 2 minutes apart.**
- **The next station changes and then changes back.** Train Tracker sometimes skips ahead one station and returns. The skipped-to station has no time from this. The earlier station is timed when the train finally leaves it.
- **The run returns to an earlier platform.** The arrival just before the split in step 2 has no time.

Stations where no scheduled trip on the route stops are excluded, such as Red Line stations that the Purple Line Express passes.

## 4. Calculate travel times and headways

- **Travel time** is from arrival at the previous station to arrival at this one, so it includes the stop at the previous station. Train Tracker does not report departures, so departure and dwell are always null for trains.
- **Headway** is the time since the previous train on the same route arrived at the same platform, on any service date. It is null when there is no earlier arrival, when the previous arrival was more than an hour before, and when another train could have arrived in between without being timed. An untimed train is considered for up to 30 minutes after its last report.

<TrainHeadwayFigure />

## 5. Match to CTA's schedule

**IDs.** Train Tracker's lines, stations and platforms use the same IDs as the schedule, except that line IDs are in lower case. Direction comes from the platforms a trip uses, counting only platforms that scheduled trips on the route use in one direction. The direction found at most of them is used. It is null if there are none, or if two directions tie.

**Trips.** Scheduled trips are matched through GTFS-Realtime, as for buses (see [Bus stop times](buses.md#7-match-to-ctas-schedule)). The run number and the line must both match, because a run number can be in use on two lines at once. The match is null in the same cases as for buses.

**Scheduled values.** Matched rows get the same four columns as buses, with these differences:

- `scheduled_travel_time` is from the scheduled arrival at the previous station.
- `scheduled_headway_seconds` is the time since the previous scheduled train on the same line. It is null if that is more than an hour.

## 6. Check the file

The rail file must pass the same checks as the bus file (see [Bus stop times](buses.md#8-check-the-file)). If it does not, the day's earlier file is kept.
