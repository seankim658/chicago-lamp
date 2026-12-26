<script>
	import CoverageFigure from '#lib/docs/figures/CoverageFigure.svelte';
</script>

# What can go missing

CTA's feeds only show the present, so a position that wasn't collected when CTA showed it is gone for good. This page lists every way that happens, and how each loss is noticed.

## Polls that never happen

- **A slow poll skips the next one.** When CTA is slow to answer, a poll can run past the next poll's time, and that next poll is skipped. This happens only while CTA is struggling, and is rare.
- **A restart can miss a poll.** When the collector restarts, such as when new code is installed, a poll can fall in the second it is down. Each restart costs at most one poll of each feed.

The coverage log has no row for a poll that never happened, so these show up as gaps in it.

## Calls that fail

A call that fails on both attempts leaves its routes out of that poll. Bus Tracker answers for 10 routes per call, so one failed bus call leaves out the buses of those 10 routes for 30 seconds. Most failures are on CTA's side, such as refused connections, timeouts, or error messages from CTA's servers.

A short failure costs little, since a bus or train missed in one poll is usually seen in the next. A long one leaves a gap in every trip it touches. When CTA's servers fail a share of calls for an hour or more, every route loses positions spread across that time, even though some polls still succeed.

## Vehicles the feeds don't show

A vehicle CTA's feeds don't report can't be in the data. A bus that Bus Tracker doesn't report, such as one whose tracking equipment isn't working, is never seen, and Train Tracker leaves some trains out, such as Yellow Line trains heading away from Oakton-Skokie (see [Known limits](known-limits.md)).

## What compaction keeps

Each night, the day's saved answers are packed into one file per feed. Only answers judged ok go in, so an error message can never be read as data. Each feed reports the same position in several polls in a row, and a position is kept once, as its first poll saw it.

A day's file for a feed is not written at all when one of its saved answers is missing from storage, or holds a value of a type CTA doesn't document, since that usually means CTA changed the feed. The day's earlier file is kept, and the day is redone once the cause is fixed, which must happen before its answers are deleted (see [How long answers are kept](data-sources.md#how-long-answers-are-kept)). A file built without one of its answers would look complete when it isn't.

## How losses are noticed

A health check runs on the collector's server every 2 minutes, and alerts the maintainer when:

- a feed has had no fully successful poll for 10 minutes. A poll of bus or train positions that lists no vehicles at all doesn't count, since CTA can answer ok while its feed is down
- over 10 percent of a feed's calls in 15 minutes failed on both attempts
- saved answers haven't reached cloud storage within 2 hours
- the server's disk is nearly full
- the server stops reporting at all, such as when it is down

The schedule download and the nightly steps alert the maintainer too, when they fail. An alert can't bring back what CTA's feeds showed while collection was failing. What it does is make the loss known the same day, and catch any fault on the archive's own side quickly.

## How the archive checks itself

Besides the rules every file must pass before it is stored (see [buses](buses.md#8-check-before-storing) and [trains](trains.md#6-check-before-storing)), each night compares the trips CTA's schedule planned with the buses and trains seen.

Each bus journey and train trip is matched to the scheduled trip CTA's GTFS-Realtime feed names for its vehicle (see [buses](buses.md#7-match-to-ctas-schedule) and [trains](trains.md#5-match-to-ctas-schedule)). A scheduled trip counts as seen when a journey or train trip with a time at 5 or more stops or stations is matched to it, so a fragment doesn't count. A trip counts once however many are matched to it, so a journey that splits in two never counts twice.

CTA's trip updates also mark the trips it cancels, by the trip's own ID or, for a detoured trip, through the detour. A cancelled trip that no journey ran is left out, since there was nothing to collect. A cancelled trip that a journey did run counts as seen. The day's share is its seen trips over its scheduled trips less the cancelled ones. Each route and direction is also split into blocks of 3 hours, from 3 a.m. to 3 a.m. the next day for buses and from midnight to midnight for trains, to show when in the day trips went unseen.

<CoverageFigure />

A trip CTA didn't run but never marked cancelled still counts as not seen, since nothing tells it apart from a trip collection missed.

Trains are counted the same way, with two differences. The Yellow Line is left out, since Train Tracker drops its trains before they arrive and nearly every one of its trips would count as not seen. And a train trip is filed under the date its train was first seen, which near midnight can differ from the date its schedule starts it. A trip due before midnight still counts as seen on its own date when its train is first seen after midnight. A trip due just after midnight, on a train first seen just before it, counts as not seen.

A day when CTA reroutes trains without changing its schedule has a low share seen even when collection worked. CTA's feed can then name trips of another day's timetable, which count as unscheduled rather than seen, and a train running another line's route often matches no trip at all. Before reading a low share as lost data, check the day's `unscheduled_trips`.
