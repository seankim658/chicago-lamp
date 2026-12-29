<script>
	import CoverageFigure from '#lib/docs/figures/CoverageFigure.svelte';
</script>

# Missing data

CTA's feeds only report current positions. A position that is not collected when it is reported cannot be recovered.

## Missed polls

| Cause | Effect |
| --- | --- |
| Slow poll | If a poll is still running when the next one is due, the next one is skipped. |
| Collector restart | At most one poll of each feed is missed per restart. |

Missed polls have no row in the coverage log.

## Failed calls

If a call fails twice, its routes are missing from that poll. Each Bus Tracker call covers up to 10 routes, so one failed call loses those routes for 30 seconds. Most failures are on CTA's side, such as refused connections, timeouts and error messages.

A single failure usually has little effect, because the next poll sees the same vehicles. A long failure leaves gaps in every trip it covers.

## Vehicles not reported

Vehicles missing from CTA's feeds are missing from the data. Examples are buses with faulty tracking equipment, and Yellow Line trains heading away from Oakton-Skokie (see [Known limits](known-limits.md)).

## Packing

Each night, the day's valid responses are packed into one file per feed. A position that appears in several polls is kept once, from the first poll that saw it.

A feed's file is not written if a saved response is missing from storage, or if a value has a type CTA does not document. The day's earlier file is kept until the cause is fixed and the day is packed again. This must happen before the raw responses are deleted (see [Data sources](data-sources.md#retention)).

## Alerts

A health check runs every 2 minutes. It alerts the maintainer when:

- a feed has had no successful poll for 10 minutes. A poll of vehicle positions that lists no vehicles does not count as successful
- more than 10 percent of a feed's calls have failed twice within 15 minutes
- saved responses have not reached cloud storage within 2 hours
- the server has less than 10 GB of free disk space
- the server stops reporting

Failed schedule downloads and nightly steps also send alerts.

## Trip coverage

Trip coverage compares the trips in CTA's schedule with the trips observed. Each observed trip is matched to the scheduled trip that GTFS-Realtime names for its vehicle (see [Bus stop times](buses.md#7-match-to-ctas-schedule) and [Train arrivals](trains.md#5-match-to-ctas-schedule)).

| Count | Meaning |
| --- | --- |
| Scheduled | Trips in the date's schedule |
| Seen | Scheduled trips matched to an observed trip with times at 5 or more stops. Each is counted once, even if several observed trips match it. |
| Cancelled | Trips that CTA's trip updates mark as cancelled and that were not seen |
| Unscheduled | Trips seen that the date's schedule does not run |

A date's share is seen trips divided by scheduled trips, not counting cancelled ones. Counts are split by route, direction and 3-hour block. Blocks run from 3 a.m. to 3 a.m. for buses, and from midnight to midnight for trains.

<CoverageFigure />

Limits of these counts:

- A trip that CTA did not run or mark as cancelled counts as not seen. It cannot be told apart from a trip that collection missed.
- The Yellow Line is excluded, because Train Tracker drops its trains before they arrive.
- A train due before midnight but first seen after it counts on its scheduled date. A train due just after midnight but first seen before it counts as not seen.
- When CTA reroutes trains without changing its schedule, the share is low even if collection worked. Check `unscheduled_trips` before treating a low share as missing data.
