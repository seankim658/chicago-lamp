<script>
	import StepList from '#lib/docs/StepList.svelte';
	import HeadwayFigure from '#lib/docs/figures/HeadwayFigure.svelte';
	import JourneyFigure from '#lib/docs/figures/JourneyFigure.svelte';
	import StopTimingFigure from '#lib/docs/figures/StopTimingFigure.svelte';
</script>

# Buses, step by step

Each night, one service date of bus pings becomes one file of bus events, with a row for each journey at each stop it passed. A ping is one position Bus Tracker reported for one bus.

<StepList />

## 1. Gather the day's pings

A bus trip's service date is the one Bus Tracker gives it, which runs from about 3 a.m. to about 3 a.m. the next day. So the date's pings are read from that collection date and the next. A ping seen in polls on both sides of midnight is kept once.

A ping without a trip ID, bus number, service date, pattern, distance or time can't be placed on a route, so it is left out.

## 2. Split trips into journeys

Bus Tracker names a trip by its trip ID, bus number and service date, but some buses keep one trip ID for many journeys up and down their route. So each trip is split into journeys, one pass of one bus along its route. A new journey starts between two pings of a trip when:

- the route changes
- more than 30 minutes pass between them
- the bus moves onto a pattern going the other way, or onto or off one whose direction is unknown
- the bus is more than 2,500 feet further back along its pattern than its last ping on that pattern, which means it started its route again

<JourneyFigure />

A fall that the bus's next ping undoes within 2 minutes, by coming back on the same pattern to or past where the fall began, is a GPS error, not a new journey. A move onto a pattern going the same way, such as onto or off a detour, stays within one journey.

## 3. Drop pings that go backwards

GPS error can put a bus a little behind where it already was. A ping behind the furthest point the bus had reached on its current pattern is left out, so no stop is crossed twice. A ping at the same point is kept, since a bus standing at a stop reports the same distance more than once.

## 4. Find each stop on the pattern

Bus Tracker reports how far along its pattern each bus is, in feet. Each stretch of a journey on one pattern uses that pattern's stops as fetched on the day of the stretch's first ping, or the latest fetch before it. Every ping of the stretch is measured against the same stops, even past midnight. A detour pattern is used with its own stops, and its rows are marked `detoured`.

A journey passed a stop when the stop lies between its first and last ping on the pattern. Stops are numbered in the order the journey passed them, straight across any change of pattern.

## 5. Time each stop

A bus's pings come about 30 seconds apart, as often as Bus Tracker is polled. A missed poll or a bus that reports late makes a longer gap now and then.

Each stop's time is found in one of three ways, and names which, as one of the methods in the data dictionary's [Time methods](data-dictionary.md#time-methods) table. A time is never guessed. It is null when the pings can't support it.

<StopTimingFigure />

- **Seen at the stop (`observed`).** When two or more pings put the bus within 100 feet of the stop along its route, about a bus length plus GPS error, the bus was seen there. Each ping must also report a position within 300 feet of the stop, since a bus that hasn't reached its route yet reports the route's start wherever it is. A ping with no position counts toward no stop. Arrival is the first of those pings, departure the last, and dwell the time between. A ping within 100 feet of two stops counts only toward the nearer one.
- **Worked out between pings (`interpolated`).** Otherwise, the time is worked out between the last ping short of the stop and the next one, in proportion to distance. It assumes the bus kept a steady speed between the two, so it is both arrival and departure, and dwell is unknown. It can be off by up to the gap between the two pings.
- **Unknown (null).** The time is left null when the two pings are more than 2 minutes apart, when the bus would have had to move between them faster than 60 miles an hour, or when no ping comes before the stop. A move faster than any bus goes is a jump in the reported position, not travel.

Most stop times are worked out between pings. Fewer are seen at the stop, and a small share is left without a time.

## 6. Work out travel times and headways

- **Travel time** runs from the previous stop's departure to this stop's arrival, within one journey, and is null when either is unknown.
- **Headway** is the time since the bus before left the same stop, on the same route and direction as Bus Tracker names them, whatever pattern either bus was on. It is null for the first bus at the stop that day, for a bus whose pattern has no direction, and wherever another bus could have left between the two unseen. Such a bus is one whose time or direction there is unknown, or a bus of another service date on the route. A headway measured past an unseen bus would be too long.
- **Passenger load** is the last one Bus Tracker reported for the bus at or before it left the stop.

<HeadwayFigure />

## 7. Match to CTA's schedule

Bus Tracker's route and stop IDs are the same as the schedule's, so each is matched as it is. A direction is matched by name: Bus Tracker calls a pattern's direction "Northbound" where the schedule says "North", and it matches only when all the schedule's trips with that name share one direction. A route, stop or direction the day's schedule doesn't have is left null, and the event keeps its times.

No ID in Bus Tracker names the scheduled trip a bus is running, but CTA's GTFS-Realtime feed does. Each journey takes the trip the feed named for its bus most often between the journey's first and last timed stops. The feed's first positions of a journey often still name the trip before, so the most named trip wins rather than the first. At times the feed gives a trip's shorter number instead of its ID. CTA's schedule lists that number as `schd_trip_id`, so it is looked up there, and it counts only when exactly one trip with it runs that day. A journey keeps no trip when no position names one, when two trips are named equally often, when the named trip isn't in the day's schedule or runs another route, or when fewer than half of the journey's timed stops are on the named trip, which means the feed named the wrong one. Matching by comparing times was rejected, since a late bus fits the next trip's times as well as its own.

A trip's scheduled times are read on the date the schedule runs it. For a bus after midnight, the feed gives the trip the previous day's date and a start time past 24:00, while the schedule lists it on the next date, so its times are read on the next date. Each stop then gets `scheduled_arrival_time`, counted from the start of the trip's service date, `scheduled_travel_time`, the scheduled time from the previous stop's departure to its arrival, and `arrival_delay_seconds`, how late the bus arrived against the schedule. It also gets `scheduled_headway_seconds`, the scheduled time since the bus due there before it on the same route and direction, to set beside the headway measured. Every bus the schedule runs that service date counts, even one that was cancelled.

## 8. Check before storing

Before the file is stored, every arrival must come no later than its departure, every journey's times must keep going forward from stop to stop, no travel time can be negative, and no journey can have two rows with the same stop number. A file that breaks a rule is not stored, and the day's earlier file is kept.
