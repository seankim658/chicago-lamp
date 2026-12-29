<script>
	import StepList from '#lib/docs/StepList.svelte';
	import HeadwayFigure from '#lib/docs/figures/HeadwayFigure.svelte';
	import JourneyFigure from '#lib/docs/figures/JourneyFigure.svelte';
	import StopTimingFigure from '#lib/docs/figures/StopTimingFigure.svelte';
</script>

# Bus stop times

Each night, one service date of bus pings is converted into one file of bus events, with one row per journey per stop. A ping is one position reported by Bus Tracker for one bus.

<StepList />

## 1. Read the day's pings

Bus Tracker assigns each trip a service date, which runs from about 3 a.m. to 3 a.m. Pings are read from that calendar date and the next. Duplicates are removed.

Pings without a trip ID, bus number, service date, pattern, distance or time are excluded.

## 2. Split trips into journeys

Some buses keep one trip ID for several runs along a route. Each trip is split into journeys, where a journey is one run of one bus along its route. A new journey starts when:

- the route changes
- more than 30 minutes pass between pings
- the bus moves to a pattern in the other direction, or to or from a pattern with no direction
- the bus moves back more than 2,500 feet along its pattern

<JourneyFigure />

A backward move is treated as GPS error if the next ping, within 2 minutes, returns to or passes the point where it began. Moving to a pattern in the same direction, such as a detour, does not start a new journey.

## 3. Remove backward pings

A ping behind the furthest point reached on the current pattern is excluded, so no stop is passed twice. Pings at the same point are kept.

## 4. Find stops on the pattern

Bus Tracker reports each bus's distance along its pattern in feet. Distances are compared with the pattern's stop list from the day of the bus's first ping on that pattern, or the latest earlier list if there is none for that day. Detour patterns use their own stops, and their rows are marked `detoured`.

A journey passes a stop if the stop is between its first and last pings on the pattern. Stops are numbered in the order passed.

## 5. Time each stop

Pings are usually about 30 seconds apart. Each time is found by one of the methods in the data dictionary ([Time methods](data-dictionary.md#time-methods)).

<StopTimingFigure />

- **`observed`** is used when two or more pings are within 100 feet of the stop along the pattern, and each reports a position within 300 feet of the stop. Arrival is the first of these pings and departure is the last. Dwell is the time between them.
- **`interpolated`** is used otherwise, from the pings before and after the stop, assuming constant speed. Arrival and departure are the same time. Dwell is null. The error can be up to the gap between the two pings.
- **null** is used when the two pings are more than 2 minutes apart, when the bus would have had to travel faster than 60 miles an hour, or when there is no ping before the stop.

A ping within 100 feet of two stops counts only for the nearer one. The 300-foot check is needed because a bus that has not reached its route yet is reported at the route's start.

Most stop times are interpolated.

## 6. Calculate travel times and headways

- **Travel time** is from departure at the previous stop to arrival at this one, within one journey. It is null if either time is null.
- **Headway** is the time since the previous bus on the same route and direction left the same stop, on any pattern. It is null for the first bus of the service date, for a pattern with no direction, and when another bus could have left in between without being timed.
- **Passenger load** is the last value reported at or before departure.

<HeadwayFigure />

## 7. Match to CTA's schedule

**IDs.** Bus Tracker's route and stop IDs are the same as those in the schedule. Directions are matched by name, such as "Northbound" to "North". IDs with no match are null, and the row keeps its times.

**Trips.** Bus Tracker does not give a scheduled trip ID, so it comes from GTFS-Realtime. Each journey is matched to the trip named most often for its bus between its first and last timed stops. If the feed gives a trip's shorter number, it is looked up in the schedule's `schd_trip_id`. The match is null when:

- no position names a trip, or two trips are named equally often
- the trip is not in the date's schedule, or is on another route
- a shorter number does not match exactly one trip that day
- fewer than half of the journey's timed stops are on the trip

Trips are not matched by comparing times, because a late bus can fit the next trip's times.

**Scheduled values.** Matched rows get these columns:

- `scheduled_arrival_time` is the scheduled arrival, in seconds from the start of the service date.
- `scheduled_travel_time` is the scheduled time from the previous stop's departure to this arrival.
- `arrival_delay_seconds` is how late the bus arrived. Early arrivals are negative.
- `scheduled_headway_seconds` is the scheduled time since the previous trip on the same route and direction, including cancelled trips.

After midnight, GTFS-Realtime gives a trip the previous day's date and a start time past 24:00, while the schedule lists it on the next date. Scheduled times are read from the next date in that case.

## 8. Check the file

A file is stored only if all of these are true. Otherwise the day's earlier file is kept.

- No arrival is after its departure.
- Times within a journey never go backwards.
- No travel time is negative.
- No journey has two rows with the same stop number.
