<script>
	import PollFigure from '#lib/docs/figures/PollFigure.svelte';
</script>

# Data sources

All data comes from CTA's public developer feeds and its published GTFS schedule. No other source is used.

## Live feeds

One server polls these feeds around the clock.

| Feed | Contents | Polled |
| --- | --- | --- |
| Bus Tracker vehicles | Each bus in service: route, pattern, distance along the pattern, and the time of the position, to the second | Every 30 seconds |
| Train Tracker positions | Each 'L' train: line, run number, destination, next station, and the time of the position | Every 30 seconds |
| Bus Tracker patterns | The stops on a pattern and the distance along it to each stop | When a pattern is first seen each day |
| Bus Tracker routes | The list of bus routes | Every 6 hours |
| GTFS-Realtime vehicle positions | Each bus and train in service, with the scheduled trip it is running. Bus positions arrive later here than in Bus Tracker | Every minute |
| GTFS-Realtime trip updates | Predicted arrival times, and cancelled or added trips | Every 15 minutes |
| GTFS-Realtime service alerts | CTA's rider alerts | Every 5 minutes |

A pattern is one version of a bus route, such as a short turn or a detour. Buses report their distance along a pattern, and the pattern's stop list converts that distance into stops.

Positions are polled at :00 and :30 of every minute. Bus Tracker accepts up to 10 routes per call, so each bus poll makes about 13 calls at the same time.

<PollFigure />

GTFS-Realtime vehicle positions give the scheduled trip each vehicle is running (see [Bus stop times](buses.md#7-match-to-ctas-schedule)). Trip updates give the trips CTA cancelled (see [Missing data](missing-data.md#how-the-archive-checks-itself)). Only trip updates from quarter-hour polls are packed. They were polled every minute for the first few days, so this keeps every day consistent.

## Retention

| Data | Kept |
| --- | --- |
| Raw responses | 180 days |
| Raw service alerts | No expiry, because they are not packed into daily files |
| Daily packed files | No expiry |
| Coverage log | No expiry |
| Schedule versions | No expiry |

Raw responses are saved before processing and never changed. They are packed into daily files each night (see [Missing data](missing-data.md#what-compaction-keeps)). Packing errors can be corrected only while the raw responses are kept. Stop times are calculated from the packed files, so they can be recalculated for any date.

## Coverage log

Every call attempt adds a row to the coverage log, with the request time, response time and outcome.

| Outcome | Meaning |
| --- | --- |
| ok | Valid response. Bus Tracker's "no data found" for a route with no buses counts as ok. |
| CTA error | CTA returned an error message |
| HTTP error | CTA's server returned an error code |
| Timeout | More than 10 seconds to connect or to send the next part of the response |
| Connection error | The connection failed before a response |
| Unreadable | The response could not be read in the requested format |

A failed call is retried once, if the retry can start at least 10 seconds before the next poll. For a feed polled every 30 seconds, that is within 20 seconds of the poll time. If a poll is still running when the next one is due, the next one is skipped. Its positions are lost, because the feeds only report current positions.

Responses are saved to the server's disk, then copied to cloud storage every 5 minutes and verified. The server's copy is deleted once the upload is verified and the file is more than 7 days old.

## Schedule

CTA's GTFS schedule is downloaded every 6 hours, and each new version is stored. Each date uses the version in effect on that date, which may not be the newest, because CTA can publish a version before it starts.

The schedule is used to convert feed IDs to GTFS IDs, add scheduled times to matched trips, and count scheduled trips. It is not used to fill in missing times.
