# Data dictionary

The data is provided by the Chicago Transit Authority. It is subject to CTA's Developer License Agreement and is not endorsed by CTA.

Each event file holds one service date of one mode, with one row for each trip at each stop or station it passed. Bus and rail files share the same columns, and a column that belongs to one mode is null in the other's files.

## Times

Every time is a UTC instant. Read it in `America/Chicago` to get local time. Each time says how it was found.

| Method         | Meaning                                                                                                                                          |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| `observed`     | Bus only. Two or more pings placed the bus within 100 feet of the stop. Arrival is the first of them and departure the last.                     |
| `interpolated` | Bus only. The bus passed the stop between two pings. The time is worked out in proportion to distance, and is both arrival and departure.        |
| `poll_change`  | Rail only. The train's next station changed between two of its reports, and the time is halfway between the times Train Tracker stamped on them. |

A time is null, rather than guessed, when the reports can't support it.

### Buses

Bus Tracker reports each bus about once a minute, so most stop times are worked out from the pings either side of the stop.

An interpolated time is good to roughly a minute, not to the second. It assumes the bus kept a steady speed between the two pings, so a stop the bus waited at between pings gets one time for both arrival and departure.

A bus stop has no time when the pings either side are more than 2 minutes apart, when the bus would have had to move between them faster than 60 miles an hour, or when no ping comes before the stop.

### Trains

Train Tracker names the station each train is heading for, and moves that on to the following station as the train reaches it. A train's arrival is the moment its next station moved on, so it is good to half the gap between the two reports, which is at most a minute. Train Tracker doesn't show when a train leaves, so trains have arrival times only.

A station arrival has no time in three cases.

- **The reports either side are more than 2 minutes apart.**
- **The train flickered.** Train Tracker sometimes names the station after next, then goes back. Neither change says when the train reached anything, so the station it skipped to keeps its row with no time.
- **The run seems to go back.** When a run names again a platform it left two or more stations earlier, its run number has most likely moved to another train. The trip is split there, and the arrival just before the split has no time.

## Columns

| Column                  | Type      | Meaning                                                                                                                                                                                                                                                                                                                                                                                                      |
| ----------------------- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `service_date`          | date      | The operating day the trip belongs to. For a bus it is Bus Tracker's own, which runs from about 3 a.m. to about 3 a.m. the next day. For a train it is the Chicago date of the trip's first report, since CTA's rail schedule starts each day at midnight.                                                                                                                                                   |
| `mode`                  | string    | `bus` or `rail`.                                                                                                                                                                                                                                                                                                                                                                                             |
| `route_id`              | string    | The GTFS route. Null when the GTFS schedule for the date has no such route.                                                                                                                                                                                                                                                                                                                                  |
| `direction_id`          | int       | The GTFS direction, 0 or 1. For a bus, null when the schedule doesn't name the bus's direction on its route. For a train, the direction given by most of the trip's rows at platforms its route uses in only one direction, and null when it has no such row or two directions tie.                                                                                                                          |
| `trip_key`              | string    | This archive's own trip identifier, the same on every rerun. For a bus it is `{service date}:{Bus Tracker trip}:{bus number}:{first ping}`, and for a train `{service date}:{line}:{run number}:{first report}`, with the line as Train Tracker names it, such as `red` or `brn`. The first ping or report is a UTC time like `20261127T140512Z`.                                                            |
| `trip_id`               | string    | The matched GTFS trip. Always null for now, because nothing in CTA's bus or train data names the GTFS trip a vehicle is running.                                                                                                                                                                                                                                                                             |
| `vehicle_label`         | string    | The bus number, as printed on the bus, or the train's run number. A run number names a train's work for part of a day, not a railcar.                                                                                                                                                                                                                                                                        |
| `pattern_id`            | string    | The Bus Tracker pattern, one variant of a route. Null for rail.                                                                                                                                                                                                                                                                                                                                              |
| `stop_id`               | string    | The GTFS stop, which for a train is the platform. Null when the schedule for the date has no such stop, though the stop's times are kept.                                                                                                                                                                                                                                                                    |
| `parent_station`        | string    | The GTFS station a rail platform belongs to. Null for buses.                                                                                                                                                                                                                                                                                                                                                 |
| `stop_sequence`         | int       | The order of the stop within the trip as observed, from 1. It counts straight through a change of pattern, so it need not match GTFS.                                                                                                                                                                                                                                                                        |
| `arrival_dt`            | timestamp | When the trip arrived at the stop.                                                                                                                                                                                                                                                                                                                                                                           |
| `arrival_method`        | string    | How `arrival_dt` was found, from the table above.                                                                                                                                                                                                                                                                                                                                                            |
| `departure_dt`          | timestamp | When the trip left the stop. Null for rail, since Train Tracker doesn't show when a train leaves.                                                                                                                                                                                                                                                                                                            |
| `departure_method`      | string    | How `departure_dt` was found, from the table above. Null for rail.                                                                                                                                                                                                                                                                                                                                           |
| `travel_time_seconds`   | int       | For a bus, seconds from the previous stop's departure to this stop's arrival. For a train, seconds from its arrival at the previous station to its arrival at this one, so it includes its stop at the previous station. Null at the first stop, and when either time is missing.                                                                                                                            |
| `dwell_time_seconds`    | int       | Seconds between arrival and departure. Only set for `observed` stops, since a bus can arrive, load and leave between two pings. Always null for rail.                                                                                                                                                                                                                                                        |
| `scheduled_travel_time` | int       | Seconds between the same two stops in the matched GTFS trip. Null wherever `trip_id` is.                                                                                                                                                                                                                                                                                                                     |
| `headway_seconds`       | int       | For a bus, seconds since the previous departure from this stop on the same route and direction. For a train, seconds since the previous train on the same route reached this platform, whatever that train's service date. Null for the first at the stop, and when a vehicle whose time is unknown could have come in between. For a train, also null when the train before came more than an hour earlier. |
| `passenger_load`        | string    | The bus's passenger load as Bus Tracker last reported it before departure, kept as is. `N/A` means Bus Tracker gave none. Null for rail.                                                                                                                                                                                                                                                                     |
| `detoured`              | bool      | True when the bus followed a detour pattern CTA published. Null for rail.                                                                                                                                                                                                                                                                                                                                    |
| `static_version`        | string    | The SHA-256 of the GTFS zip the IDs come from. Null when no schedule covers the date, and the GTFS IDs are then null too.                                                                                                                                                                                                                                                                                    |
| `pipeline_version`      | string    | The version of the code that wrote the row.                                                                                                                                                                                                                                                                                                                                                                  |

## Known limits

**Not every scheduled trip is in the files.** A trip is missing when collection missed it or when CTA didn't run it, and the data can't tell those apart.

### Buses

These come from how Bus Tracker reports buses. The three that give false times each touch well under 1 percent of stop times.

- **A first stop's dwell includes layover.** A bus waiting at the start of its route before leaving shows a long dwell at its first stop.
- **A headway after a long gap in service is kept.** It is the true wait a rider at the stop would have had.
- **An arrival after a position jump can be early.** Bus Tracker sometimes reports a bus far ahead of where it is, then repeats that position for a few minutes. When that position is at a stop, the stop's `observed` arrival is the time of the jump, before the bus got there.
- **A departure from a frozen position can be late.** Bus Tracker sometimes repeats a bus's position while it keeps moving, then catches up all at once. When that position is at a stop, the stop's `observed` departure is the last repeat, after the bus left.
- **A bus that starts its trip away from its route can show a false first stop time.** Bus Tracker reports such a bus at the first stop until it reaches its route. Its first stop then gets an `observed` arrival and departure, though the bus wasn't there, and the stops it skipped have no times.

### Trains

These come from how Train Tracker reports trains and how CTA's schedule describes its lines.

- **Travel times include holds.** CTA sometimes holds trains between stations, most often late at night on the Blue Line between Jefferson Park and Harlem and on the Red Line south of Roosevelt. A held train can go 20 minutes without a report, and the travel time to its next station includes the whole hold.
- **Stations a line runs through without stopping have no events.** Purple Line express trains name the Red and Brown Line stations they pass, and those give no rows.
- **A train sent off its line keeps only its line's stations.** On weekdays CTA moves some trains between lines around the rush hours, such as Orange Line trains to Kimball and Brown Line trains to Midway. Such a train keeps its own line's `route_id`, and has rows only at stations its line stops at. Orange Line trains going to Kimball use Loop platforms their line never uses, so they have no `direction_id`.
- **The Yellow Line has no events.** Train Tracker shows a Yellow Line train only while it heads for Oakton-Skokie, and drops it once it leaves for Howard or Dempster-Skokie. Its next station never moves on, so no arrival can be seen.
- **Five lines have one direction.** CTA's schedule counts a Brown, Orange, Pink or Purple Line trip out round the Loop and back as one trip in one direction, so every trip of those lines has the same `direction_id`. Purple Line trips between Linden and Howard, and every Yellow Line trip, have that same `direction_id` whichever way they go. Use `stop_id`, which names one platform, to tell the two ways apart.
- **Purple Line trains reach the Loop only on weekdays.** Express trips run in the weekday rush hours, so at other times Purple Line trips run only between Linden and Howard.
- **Jarvis is seldom named.** Train Tracker rarely names Jarvis as a Purple Line train's next station, so few trips have a row there.
- **A run number can move to another train unseen.** A trip is split only when its run seems to go back over stations it passed. A run number that moves to a train further ahead can't be seen, so one trip can hold two trains.
- **A headway after an overnight shutdown is null.** On lines that stop overnight, the first train of the morning at each platform has no headway, since the gap is a break in service rather than a wait.
