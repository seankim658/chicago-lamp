# Data dictionary

The data is provided by the Chicago Transit Authority. It is subject to CTA's Developer License Agreement and is not endorsed by CTA.

Each event file holds one service date of one mode, with one row for each trip at each stop it passed. Bus files come first. Rail files will share the same columns, and are not published yet.

## Times

Every time is a UTC instant. Read it in `America/Chicago` to get local time.

Bus Tracker reports each bus about once a minute, so most stop times are worked out from the pings either side of the stop. Each time says how it was found.

| Method         | Meaning                                                                                                                                                |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `observed`     | Two or more pings placed the bus within 100 feet of the stop. Arrival is the first of them and departure the last.                                    |
| `interpolated` | The bus passed the stop between two pings. The time is worked out in proportion to distance, and is both arrival and departure.                       |
| `poll_change`  | Rail only. The time is the midpoint between the last poll before a change and the first poll after it.                                                |

An interpolated time is good to roughly a minute, not to the second. It assumes the bus kept a steady speed between the two pings, so a stop the bus waited at between pings gets one time for both arrival and departure.

A stop has no time, rather than a guessed one, when the pings can't support it. That happens when the pings either side are more than 2 minutes apart, when the bus would have had to move between them faster than 60 miles an hour, or when no ping comes before the stop.

## Columns

| Column                  | Type      | Meaning                                                                                                                                                                                                 |
| ----------------------- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `service_date`          | date      | The operating day the trip belongs to. For buses it is Bus Tracker's own, which runs from about 3 a.m. to about 3 a.m. the next day.                                                                    |
| `mode`                  | string    | `bus` or `rail`.                                                                                                                                                                                        |
| `route_id`              | string    | The GTFS route. Null when the GTFS schedule for the date has no such route.                                                                                                                            |
| `direction_id`          | int       | The GTFS direction, 0 or 1. Null when the schedule doesn't name the bus's direction on its route.                                                                                                        |
| `trip_key`              | string    | This archive's own trip identifier, the same on every rerun. For a bus it is `{service date}:{Bus Tracker trip}:{bus number}:{first ping}`, with the first ping as a UTC time like `20261127T140512Z`. |
| `trip_id`               | string    | The matched GTFS trip. Always null for buses for now, because nothing in CTA's bus data names the GTFS trip a bus is running.                                                                         |
| `vehicle_label`         | string    | The bus number, as printed on the bus, or the train's run number.                                                                                                                                        |
| `pattern_id`            | string    | The Bus Tracker pattern, one variant of a route. Null for rail.                                                                                                                                          |
| `stop_id`               | string    | The GTFS stop. Null when the schedule for the date has no such stop, though the stop's times are kept.                                                                                                  |
| `parent_station`        | string    | The GTFS station a rail platform belongs to. Null for buses.                                                                                                                                             |
| `stop_sequence`         | int       | The order of the stop within the trip as observed, from 1. It counts straight through a change of pattern, so it need not match GTFS.                                                                  |
| `arrival_dt`            | timestamp | When the trip arrived at the stop.                                                                                                                                                                       |
| `arrival_method`        | string    | How `arrival_dt` was found, from the table above.                                                                                                                                                        |
| `departure_dt`          | timestamp | When the trip left the stop.                                                                                                                                                                             |
| `departure_method`      | string    | How `departure_dt` was found, from the table above.                                                                                                                                                      |
| `travel_time_seconds`   | int       | Seconds from the previous stop's departure to this stop's arrival. Null at the first stop, and when either time is missing.                                                                             |
| `dwell_time_seconds`    | int       | Seconds between arrival and departure. Only set for `observed` stops, since a bus can arrive, load and leave between two pings. Always null for rail for now.                                           |
| `scheduled_travel_time` | int       | Seconds between the same two stops in the matched GTFS trip. Null wherever `trip_id` is.                                                                                                                 |
| `headway_seconds`       | int       | Seconds since the previous departure from this stop on the same route and direction. Null for the first departure at the stop, and when a bus whose time is unknown could have left in between.        |
| `passenger_load`        | string    | The bus's passenger load as Bus Tracker last reported it before departure, kept as is. `N/A` means Bus Tracker gave none. Null for rail.                                                                 |
| `detoured`              | bool      | True when the bus followed a detour pattern CTA published.                                                                                                                                              |
| `static_version`        | string    | The SHA-256 of the GTFS zip the IDs come from. Null when no schedule covers the date, and the GTFS IDs are then null too.                                                                                |
| `pipeline_version`      | string    | The version of the code that wrote the row.                                                                                                                                                              |

## Known limits

These come from how Bus Tracker reports buses. The three that give false times each touch well under 1 percent of stop times.

- **A first stop's dwell includes layover.** A bus waiting at the start of its route before leaving shows a long dwell at its first stop.
- **A headway after a long gap in service is kept.** It is the true wait a rider at the stop would have had.
- **An arrival after a position jump can be early.** Bus Tracker sometimes reports a bus far ahead of where it is, then repeats that position for a few minutes. When that position is at a stop, the stop's `observed` arrival is the time of the jump, before the bus got there.
- **A departure from a frozen position can be late.** Bus Tracker sometimes repeats a bus's position while it keeps moving, then catches up all at once. When that position is at a stop, the stop's `observed` departure is the last repeat, after the bus left.
- **A bus that starts its trip away from its route can show a false first stop time.** Bus Tracker reports such a bus at the first stop until it reaches its route. Its first stop then gets an `observed` arrival and departure, though the bus wasn't there, and the stops it skipped have no times.
- **Not every scheduled trip is in the files.** A trip is missing when collection missed it or when CTA didn't run it, and the data can't tell those apart.
