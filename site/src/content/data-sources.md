<script>
	import PollFigure from '#lib/docs/figures/PollFigure.svelte';
</script>

# Where the data comes from

Everything comes from CTA's public developer feeds and the schedule CTA publishes. Nothing comes from rider apps, websites or any other source.

## The live feeds

A collector on one server asks CTA's feeds for the position of every vehicle, around the clock.

| Feed                            | What it gives                                                                                                                                   | How often it's asked                                  |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| Bus Tracker vehicles            | Every bus in service: its route, its pattern, how far along the pattern it is, and the time Bus Tracker stamped on that position, to the second | Every 30 seconds                                      |
| Train Tracker positions         | Every 'L' train: its line, run number, destination, the station it's heading for, and the time Train Tracker stamped on that position           | Every 30 seconds                                      |
| Bus Tracker patterns            | The stops of one version of a route, and how far along it each stop is                                                                          | The first time a bus is seen on that version each day |
| Bus Tracker routes              | The list of bus routes                                                                                                                          | Every 6 hours                                         |
| GTFS-Realtime vehicle positions | Every bus and train in service, with the scheduled trip CTA says it is running. Bus positions here arrive later than Bus Tracker's              | Every minute                                          |
| GTFS-Realtime trip updates      | Predicted arrival times for each trip, and the trips CTA has cancelled or added                                                                 | Every 15 minutes                                      |
| GTFS-Realtime service alerts    | The service alerts CTA posts for riders                                                                                                         | Every 5 minutes                                       |

A pattern is one version of a bus route, such as the short turn of a route or a detour. Buses report how far along their pattern they are, so the patterns are what turn those distances into stops.

Polls run on the clock, at :00 and :30 of every minute. Bus Tracker answers for at most 10 routes per call, so each bus poll is about 13 calls, made at the same time.

<PollFigure />

Each night the GTFS-Realtime vehicle positions and trip updates are packed into daily files, as Bus Tracker's and Train Tracker's answers are. The vehicle positions name the scheduled trip each bus and train is running (see [buses](buses.md#7-match-to-ctas-schedule)). The trip updates name the trips CTA cancelled (see [What can go missing](missing-data.md#how-the-archive-checks-itself)). Trip updates are packed from the polls on the quarter hour only, so the first days, when they were polled every minute, look like the rest.

## How long answers are kept

Each answer is saved exactly as CTA sent it, before anything reads it, and is never changed afterwards. Each night the day's answers are packed into daily files, which are kept for good (see [What compaction keeps](missing-data.md#what-compaction-keeps)).

The answers themselves are deleted after 180 days, since they take up more space than everything built from them. Service alerts are the exception. They aren't packed into daily files, so their answers are all kept.

A mistake in how the answers were packed can be fixed only while they are kept. Every later step reads the daily files, so a mistake in how times are worked out can be fixed for any day already collected.

Every attempt at a call also gets a row in a coverage log, saying when it was asked, when CTA answered, and how it went.

| Outcome          | Meaning                                                                                                              |
| ---------------- | -------------------------------------------------------------------------------------------------------------------- |
| ok               | A valid answer. Bus Tracker's "no data found" for a route with no buses out counts as ok, since it is a true answer. |
| CTA error        | CTA answered, but with an error message of its own                                                                   |
| HTTP error       | CTA's server answered with an error code                                                                             |
| Timeout          | CTA took more than 10 seconds to connect, or to send the next part of its answer                                     |
| Connection error | The connection failed before any answer                                                                              |
| Unreadable       | The answer couldn't be read as the format asked for                                                                  |

A call that isn't ok is tried once more, if there is time before the next poll. A retry must start at least 10 seconds before the next poll, so on a feed polled every 30 seconds it can start up to 20 seconds after its poll time. When a poll runs past the next poll's time, that next poll is skipped rather than run late. The positions it would have seen are lost, since the feeds only ever show the present.

Answers are saved first on the server's own disk, then copied to cloud storage every 5 minutes and checked. A copy on the server is deleted only once it is safely stored and over a week old, so an outage at the storage provider loses nothing.

## The schedule

CTA's schedule, in the GTFS format, is downloaded every 6 hours, and each new version is kept for good. Each day uses the version that was in effect that day, which is not always the newest, since CTA can post a version before it starts.

The schedule turns the IDs CTA's feeds use into GTFS IDs, gives each matched trip its scheduled times, and counts how many trips were planned. It is never used to fill in a time the feeds didn't show.
