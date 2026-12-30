# Null values

Null means the value is not known. It does not mean zero, or that the event did not happen.

## Times

- **Long gaps.** Null when the pings or reports before and after a stop are more than 2 minutes apart. See [Bus stop times](buses.md#5-time-each-stop) and [Train arrivals](trains.md#3-find-each-arrival).
- **Position jumps.** Null when a bus would have had to travel faster than 60 miles an hour between pings. See [Bus stop times](buses.md#5-time-each-stop).
- **Buses not at the stop.** Pings that report a position more than 300 feet from a stop are not used to time it. See [Bus stop times](buses.md#5-time-each-stop).
- **Conflicting train reports.** Null when the next station changes and then changes back, or when a run returns to an earlier platform. See [Train arrivals](trains.md#3-find-each-arrival).
- **Train departures and dwell.** Always null, because Train Tracker does not report departures. See [Train arrivals](trains.md#4-calculate-travel-times-and-headways).
- **Bus dwell.** Null unless two or more pings place the bus at the stop. See [Bus stop times](buses.md#5-time-each-stop).

## Headways

- **Untimed vehicles.** Null when another vehicle could have come in between without being timed. The other cases are in [Bus stop times](buses.md#6-calculate-travel-times-and-headways) and [Train arrivals](trains.md#4-calculate-travel-times-and-headways).

## Schedule matches

- **Trips.** Null when GTFS-Realtime gives no clear match. Trips are not matched by comparing times. See [Bus stop times](buses.md#7-match-to-ctas-schedule) and [Train arrivals](trains.md#5-match-to-ctas-schedule).
- **Routes, stops and directions.** Null when the date's schedule has no match. The row keeps its times.

## Not included in the data

- **Yellow Line arrivals.** The files have no rows for them. See [Known limits](known-limits.md#trains).
- **Train map positions.** These are not used, because they often jump. Arrivals come only from changes in the next station.
