<script>
	import ColumnList from '#lib/docs/ColumnList.svelte';
</script>

# Data dictionary

Each event file covers one service date and one mode, with one row per trip per stop or station. Bus and rail files have the same columns. Columns that apply to only one mode are null in the other.

## Files

Files are at `https://data.chicago-lamp.com/`.

| File | One row per |
| --- | --- |
| `bus/events/{date}.parquet` | Bus trip and stop |
| `rail/events/{date}.parquet` | Train trip and station |
| `bus/trip_coverage/{date}.parquet` | Bus route, direction and 3-hour block |
| `rail/trip_coverage/{date}.parquet` | Rail route, direction and 3-hour block |

`index.json` lists every file with its row count, size and coverage. `NOTICE.txt` contains the CTA data notice. The newest 3 dates are rebuilt each night, so those files can change.

DuckDB can read the files over HTTPS but cannot list them. To read several dates, get the paths from `index.json`:

```sql
SET VARIABLE files = (
    SELECT list('https://data.chicago-lamp.com/' || file.path)
    FROM (
        SELECT unnest(files) AS file
        FROM read_json('https://data.chicago-lamp.com/index.json')
    )
    WHERE file.kind = 'events'
      AND file.mode = 'bus'
      AND file.service_date BETWEEN '2026-12-14' AND '2026-12-18'
);

SELECT service_date, count(*) AS stops
FROM read_parquet(getvariable('files'))
GROUP BY service_date
ORDER BY service_date;
```

## Time methods

Times are in UTC. Convert to `America/Chicago` for local time.

| Method | Meaning |
| --- | --- |
| `observed` | Bus only. Two or more pings were within 100 feet of the stop along the route, with positions within 300 feet of it. Arrival is the first and departure is the last. |
| `interpolated` | Bus only. Calculated from the pings before and after the stop, by distance. Arrival and departure are the same. |
| `poll_change` | Rail only. Halfway between the two reports where the train's next station changed. |

Times that cannot be determined are null. See [Bus stop times](buses.md#5-time-each-stop) and [Train arrivals](trains.md#3-find-each-arrival) for how each is calculated and how large the error can be.

## Columns

| Column | Type | Mode | Meaning |
| --- | --- | --- | --- |
| **Trip** |  |  |  |
| `service_date` | date | Both | Operating day of the trip. Bus dates run from about 3 a.m. to 3 a.m. and come from Bus Tracker. Rail dates are the Chicago date of the trip's first report. |
| `mode` | string | Both | `bus` or `rail`. |
| `route_id` | string | Both | GTFS route. Null if the date's schedule does not have it. |
| `direction_id` | int | Both | GTFS direction, 0 or 1. Null if the direction cannot be matched to the schedule. For trains, it comes from the platforms used. |
| `direction` | string | Both | Schedule's name for `direction_id`, such as `North`. Null if `direction_id` is null, and for the Brown, Orange, Pink, Purple and Yellow Lines, which have no direction names in the schedule. |
| `direction_destination` | string | Both | Destination of the matched trip, such as `Howard`, from the last sign listed in its stop times. Null if `trip_id` is null. |
| `trip_key` | string | Both | This archive's trip ID. It does not change when files are rebuilt. Bus: `{service date}:{Bus Tracker trip}:{bus number}:{first ping}`. Rail: `{service date}:{line}:{run number}:{first report}`, with lines named as in Train Tracker, such as `red` or `brn`. The last part is a UTC time such as `20261127T140512Z`. |
| `trip_id` | string | Both | Matched GTFS trip, from GTFS-Realtime. Always the full `trip_id`, even if the feed gave the shorter `schd_trip_id`. Null if there is no clear match. |
| `start_time` | int | Both | Scheduled departure from the matched trip's first stop, in the same units as `scheduled_arrival_time`. Null if `trip_id` is null. |
| `stop_count` | int | Both | Number of rows for this trip in the file, with or without times. It may differ from the schedule. |
| `vehicle_label` | string | Both | Bus number, or train run number. Run numbers do not identify railcars. |
| `pattern_id` | string | Bus | Bus Tracker pattern. Null for rail. |
| **Stop** |  |  |  |
| `stop_id` | string | Both | GTFS stop, or platform for trains. Null if the date's schedule does not have it. |
| `parent_station` | string | Rail | GTFS station of the platform. Null for buses. |
| `stop_sequence` | int | Both | Order of the stop in the observed trip, from 1. It may differ from the GTFS stop sequence. |
| **Times** |  |  |  |
| `arrival_dt` | timestamp | Both | Arrival time. |
| `arrival_method` | string | Both | Method used for `arrival_dt`. |
| `departure_dt` | timestamp | Bus | Departure time. Null for rail. |
| `departure_method` | string | Bus | Method used for `departure_dt`. Null for rail. |
| **Measures and flags** |  |  |  |
| `travel_time_seconds` | int | Both | Bus: previous stop's departure to this arrival. Rail: previous station's arrival to this arrival, including the stop there. Null at the first stop, or if either time is null. |
| `dwell_time_seconds` | int | Bus | Arrival to departure. Only set for `observed` stops. Null for rail. |
| `scheduled_arrival_time` | int | Both | Scheduled arrival of the matched trip, in seconds from the start of `service_date`. For example, 8 a.m. is 28800. Values pass 86400 after the next midnight, and are negative for a train due before midnight but first seen after it. On days when the clocks change, it counts from noon minus 12 hours, as in GTFS. Null if `trip_id` is null or the stop is not on the matched trip. |
| `scheduled_travel_time` | int | Both | Scheduled seconds between the same two points as `travel_time_seconds`. Null if `trip_id` is null, at the first stop, if either stop is not on the matched trip, or if the schedule has the stops in the opposite order. |
| `arrival_delay_seconds` | int | Both | `arrival_dt` minus the scheduled arrival. Positive is late, negative is early. Null if either is null. |
| `headway_seconds` | int | Both | Bus: seconds since the previous departure from this stop on the same route and direction. Rail: seconds since the previous arrival at this platform on the same route. Null if there is no previous vehicle, if this row has no time, or if another vehicle could have come in between without being timed. Also null for buses on a pattern with no direction, and for trains when the previous arrival was more than an hour before. Bus headways use Bus Tracker's route and direction, so they can be set when `route_id` or `direction_id` is null. |
| `scheduled_headway_seconds` | int | Both | Scheduled seconds since the previous trip, grouped as in `headway_seconds`. Includes cancelled and unseen trips. Null if `scheduled_arrival_time` is null, if the matched trip is not scheduled on the date, for the first bus of the service date, or for trains when the gap is more than an hour. |
| `passenger_load` | string | Bus | Last passenger load Bus Tracker reported at or before departure. `N/A` means none was reported. Null if the departure time is null, and for rail. |
| `detoured` | bool | Bus | True if the bus was on a CTA detour pattern. Null for rail. |
| **Versions** |  |  |  |
| `static_version` | string | Both | SHA-256 of the GTFS zip used. Null if no schedule covers the date, in which case the GTFS IDs are also null. |
| `pipeline_version` | string | Both | Version of the code that wrote the row. |

<ColumnList />

## Trip coverage

Each row counts trips for one route, direction and 3-hour block. Bus blocks run from 3 a.m. to 3 a.m., and rail blocks from midnight to midnight. To get the share seen, divide `seen_trips` by `scheduled_trips` minus `cancelled_trips`.

Rail files exclude the Yellow Line. A high `unscheduled_trips` count means CTA ran service that is not in the date's schedule, so the share seen is not reliable for that block. Trains running another line's route often match no trip and are not counted.

| Column | Type | Meaning |
| --- | --- | --- |
| `service_date` | date | Service date of the block. |
| `route_id` | string | GTFS route. |
| `direction_id` | int | GTFS direction, 0 or 1. |
| `block_start_hour` | int | Start of the block, in hours after midnight on the service date. Bus: 3 to 24. Rail: 0 to 21. |
| `scheduled_trips` | int | Trips scheduled to start in the block. |
| `seen_trips` | int | Scheduled trips matched to an observed trip with times at 5 or more stops or stations. |
| `cancelled_trips` | int | Scheduled trips not seen and marked cancelled by CTA. |
| `unscheduled_trips` | int | Trips seen that are not scheduled on the date. Not included in the other counts. |
| `static_version` | string | SHA-256 of the GTFS zip used. |
| `pipeline_version` | string | Version of the code that wrote the row. |

## Known limits

See [Known limits](known-limits.md).
