# How the data is made

The data is provided by the Chicago Transit Authority. It is subject to CTA's Developer License Agreement and is not endorsed by CTA.

This guide explains how the event files are built from CTA's feeds, and what they can and can't tell you. The [data dictionary](data-dictionary.md) says what each column holds.

## Where the data comes from

Everything comes from CTA's public developer feeds and the schedule CTA publishes. Nothing comes from rider apps, websites or any other source.

### The live feeds

A collector on one server asks CTA's feeds for the position of every vehicle, around the clock.

| Feed                    | What it gives                                                                                                                                   | How often it's asked                                  |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| Bus Tracker vehicles    | Every bus in service: its route, its pattern, how far along the pattern it is, and the time Bus Tracker stamped on that position, to the second | Every 30 seconds                                      |
| Train Tracker positions | Every 'L' train: its line, run number, destination, the station it's heading for, and the time Train Tracker stamped on that position           | Every 30 seconds                                      |
| Bus Tracker patterns    | The stops of one version of a route, and how far along it each stop is                                                                          | The first time a bus is seen on that version each day |
| Bus Tracker routes      | The list of bus routes                                                                                                                          | Every 6 hours                                         |

A pattern is one version of a bus route, such as the short turn of a route or a detour. Buses report how far along their pattern they are, so the patterns are what turn those distances into stops.

Polls run on the clock, at :00 and :30 of every minute. Bus Tracker answers for at most 10 routes per call, so each bus poll is about 13 calls, made at the same time.

CTA also publishes GTFS-Realtime feeds. The collector can read them, but they need a key CTA hasn't issued, so none have been collected.

### Every answer is kept

Each answer is saved exactly as CTA sent it, before anything reads it, and is never changed afterwards. Every step after collection can be rerun from these saved answers, so a mistake found later can be fixed for every day already collected.

Every attempt at a call also gets a row in a coverage log, saying when it was asked, when CTA answered, and how it went.

| Outcome          | Meaning                                                                                                              |
| ---------------- | -------------------------------------------------------------------------------------------------------------------- |
| ok               | A valid answer. Bus Tracker's "no data found" for a route with no buses out counts as ok, since it is a true answer. |
| CTA error        | CTA answered, but with an error message of its own                                                                   |
| HTTP error       | CTA's server answered with an error code                                                                             |
| Timeout          | CTA took more than 10 seconds to connect, or to send the next part of its answer                                     |
| Connection error | The connection failed before any answer                                                                              |
| Unreadable       | The answer couldn't be read as the format asked for                                                                  |

A call that isn't ok is tried once more, if there is time before the next poll. A retry can start up to 20 seconds after its poll time. When a poll runs past the next poll's time, that next poll is skipped rather than run late. The positions it would have seen are lost, since the feeds only ever show the present.

Answers are saved first on the server's own disk, then copied to cloud storage every 5 minutes and checked. A copy on the server is deleted only once it is safely stored and over a week old, so an outage at the storage provider loses nothing.

### The schedule

CTA's schedule, in the GTFS format, is downloaded every 6 hours, and each new version is kept for good. Each day uses the version that was in effect that day, which is not always the newest, since CTA can post a version before it starts.

The schedule is used to turn the IDs CTA's feeds use into GTFS IDs, and to count how many trips were planned. It is never used to fill in a time the feeds didn't show.

## What can go missing

CTA's feeds only show the present, so a position that wasn't collected when CTA showed it is gone for good. This section lists every way that happens, and how each loss is noticed.

### Polls that never happen

- **A slow poll skips the next one.** When CTA is slow to answer, a poll can run past the next poll's time, and that next poll is skipped. This happens only while CTA is struggling. In the first 10 days of collection, 6 bus polls were skipped this way, and no train polls.
- **A restart can miss a poll.** When the collector restarts, such as when new code is installed, a poll can fall in the second it is down. Each restart costs at most one poll of each feed. In the first 10 days of collection, restarts cost 3 polls of each feed.

The coverage log has no row for a poll that never happened, so these show up as gaps in it.

### Calls that fail

A call that fails on both attempts leaves its routes out of that poll. Bus Tracker answers for 10 routes per call, so one failed bus call leaves out the buses of those 10 routes for 30 seconds. Most failures are on CTA's side, such as refused connections, timeouts, or error messages from CTA's servers.

A short failure costs little, since a bus or train missed in one poll is usually seen in the next. A long one leaves a gap in every trip it touches. For example, from about 3 to 5 p.m. on December 1, 2026, CTA's servers failed about one bus call in seven, and each route lost about 18 minutes of positions spread across those two hours.

### Vehicles the feeds don't show

A vehicle CTA's feeds don't report can't be in the data. A bus that Bus Tracker doesn't report, such as one whose tracking equipment isn't working, is never seen, and Train Tracker leaves some trains out, such as Yellow Line trains heading away from Oakton-Skokie (see [Known limits](#known-limits)).

### What compaction keeps

Each night, the day's saved answers are packed into one file per feed. Only answers judged ok go in, so an error message can never be read as data. Each feed reports the same position in several polls in a row, and a position is kept once, as its first poll saw it.

A day's file for a feed is not written at all when one of its saved answers is missing from storage, or holds a value of a type CTA doesn't document, since that usually means CTA changed the feed. The day's earlier file is kept, and the day is redone once the cause is fixed. A file built without one of its answers would look complete when it isn't.

### How losses are noticed

A health check runs on the collector's server every 2 minutes, and alerts the maintainer when:

- a feed has had no fully successful poll for 10 minutes
- over 10 percent of a feed's calls in 15 minutes failed on both attempts
- saved answers haven't reached cloud storage within 2 hours
- the server's disk is nearly full
- the server stops reporting at all, such as when it is down

The schedule download and the nightly steps alert the maintainer too, when they fail. An alert can't bring back what CTA's feeds showed while collection was failing. What it does is make the loss known the same day, and catch any fault on the archive's own side quickly.

## Buses, step by step

Each night, one service date of bus pings becomes one file of bus events, with a row for each journey at each stop it passed. A ping is one position Bus Tracker reported for one bus.

### 1. Gather the day's pings

A bus trip's service date is the one Bus Tracker gives it, which runs from about 3 a.m. to about 3 a.m. the next day. So the date's pings are read from that collection date and the next. A ping seen in polls on both sides of midnight is kept once.

A ping without a trip ID, bus number, service date, pattern, distance or time can't be placed on a route, so it is left out.

### 2. Split trips into journeys

Bus Tracker names a trip by its trip ID, bus number and service date, but some buses keep one trip ID for many journeys up and down their route. So each trip is split into journeys, one pass of one bus along its route. A new journey starts between two pings of a trip when:

- the route changes
- more than 30 minutes pass between them
- the bus moves onto a pattern going the other way, or onto one whose direction is unknown
- the bus falls more than 2,500 feet back along its pattern, which means it started its route again

A fall that the bus's next ping undoes within 2 minutes, by coming back to or past where the fall began, is a GPS error, not a new journey. A move onto a pattern going the same way, such as onto or off a detour, stays within one journey.

### 3. Drop pings that go backwards

GPS error can put a bus a little behind where it already was. A ping behind the furthest point the bus had reached on its current pattern is left out, so no stop is crossed twice. A ping at the same point is kept, since a bus standing at a stop reports the same distance more than once. On December 4, 2026, this left out about 1 ping in 180.

### 4. Find each stop on the pattern

Bus Tracker reports how far along its pattern each bus is, in feet. Each stretch of a journey on one pattern uses that pattern's stops as fetched on the day of the stretch's first ping, or the latest fetch before it. Every ping of the stretch is measured against the same stops, even past midnight. A detour pattern is used with its own stops, and its rows are marked `detoured`.

A journey passed a stop when the stop lies between its first and last ping on the pattern. Stops are numbered in the order the journey passed them, straight across any change of pattern.

### 5. Time each stop

A bus's pings come about 30 seconds apart, as often as Bus Tracker is polled. On December 4 and 6, 2026, half the gaps between one bus's pings were 30 seconds or less, 90 percent were 43 seconds or less, and 99 percent were under a minute.

Each stop's time is found in one of three ways, and names which, as one of the methods in the data dictionary's [Time methods](data-dictionary.md#time-methods) table. A time is never guessed. It is null when the pings can't support it.

- **Seen at the stop (`observed`).** When two or more pings put the bus within 100 feet of the stop, about a bus length plus GPS error, the bus was seen there. Arrival is the first of those pings, departure the last, and dwell the time between. A ping within 100 feet of two stops counts only toward the nearer one.
- **Worked out between pings (`interpolated`).** Otherwise, the time is worked out between the last ping short of the stop and the next one, in proportion to distance. It assumes the bus kept a steady speed between the two, so it is both arrival and departure, and dwell is unknown. It can be off by up to the gap between the two pings.
- **Unknown (null).** The time is left null when the two pings are more than 2 minutes apart, when the bus would have had to move between them faster than 60 miles an hour, or when no ping comes before the stop. A move faster than any bus goes is a jump in the reported position, not travel.

On December 4, 2026, about 11 percent of the stops buses passed were seen, 88 percent were worked out between pings, and 1.4 percent were left without a time.

### 6. Work out travel times and headways

- **Travel time** runs from the previous stop's departure to this stop's arrival, within one journey, and is null when either is unknown.
- **Headway** is the time since the bus before left the same stop, on the same route and direction as Bus Tracker names them, whatever pattern either bus was on. It is null for the first bus at the stop that day, for a bus whose pattern has no direction, and wherever another bus could have left between the two unseen. Such a bus is one whose time or direction there is unknown, or a bus of another service date on the route. A headway measured past an unseen bus would be too long.
- **Passenger load** is the last one Bus Tracker reported for the bus at or before it left the stop.

### 7. Match to CTA's schedule

Bus Tracker's route and stop IDs are the same as the schedule's, so each is matched as it is. A direction is matched by name: Bus Tracker calls a pattern's direction "Northbound" where the schedule says "North", and it matches only when all the schedule's trips with that name share one direction. A route, stop or direction the day's schedule doesn't have is left null, and the event keeps its times.

No ID in Bus Tracker names the scheduled trip a bus is running, so `trip_id` and `scheduled_travel_time` are always null. Matching by comparing times was rejected, since a late bus fits the next trip's times as well as its own.

### 8. Check before storing

Before the file is stored, every arrival must come no later than its departure, every journey's times must keep going forward from stop to stop, no travel time can be negative, and no journey can have two rows with the same stop number. A file that breaks a rule is not stored, and the day's earlier file is kept.

## Trains, step by step

Each night, one service date of train reports becomes one file of rail events, with a row for each trip at each station it arrived at. A report is one position Train Tracker gave for one train.

### 1. Gather the day's reports

A train trip's service date is the Chicago date of its first report, since CTA's rail schedule starts each day at midnight. Reports are read from the day before, the day itself and the day after, so a trip running past midnight is whole, and one already under way at midnight keeps the date it started on. A report seen in polls on both sides of midnight is kept once.

Every time comes from the time Train Tracker stamped on a report, not from when it was polled. Reports were 10 to 45 seconds old when first polled, so poll times would make every arrival late.

A report without a line, run number, time or next station can't place a train, so it is left out.

### 2. Split runs into trips

Train Tracker names each train by its line and run number, but a run number names a train's work for part of a day, not one trip. So each run is split into trips, each one journey from one end of its line to the other. A new trip starts between two reports of a run when:

- the destination changes
- more than 30 minutes pass between them
- the run names again a platform it left two or more stations before

The last cut is there because Train Tracker can move a run number from one train to another. A run seen going back over stations it had passed is a different train from there on.

Brown, Orange, Pink and Purple Line express trips out round the Loop and back are one trip each, as CTA's schedule counts them. Their destination changes from "Loop" partway round, and that change doesn't start a new trip. Train Tracker's direction flag alone never starts one either, since on some lines it flips with no change of destination.

### 3. Find each arrival

Train Tracker names the station each train is heading for, and moves that on to the following station as the train reaches it. Each change of a train's next station is an arrival at the station it named before, at the platform it named. Its time is halfway between the two reports either side of the change, so it can be off by up to half the gap between them, which is at most a minute.

A station arrival has no time in three cases.

- **The reports either side are more than 2 minutes apart.**
- **The train flickered.** Train Tracker sometimes names the station after next, then goes back. Neither change says when the train reached anything, so the station it skipped to keeps its row with no time, and the station before takes its time from the change that finally leaves it.
- **The run seems to go back.** The arrival just before a split at a repeated platform (step 2) has no time, since the run number may have moved to another train there.

A train also names stations its line runs through without stopping, such as the Red and Brown Line stations a Purple Line express passes. An arrival at a station no trip of its route stops at is left out.

On December 4, 2026, 94 percent of arrivals had a time.

### 4. Work out travel times and headways

- **Travel time** runs from the trip's arrival at its previous station to its arrival at this one, so it includes the stop at the previous station. Train Tracker doesn't show when a train leaves, so trains have no departure or dwell times.
- **Headway** is the time since the train before on the same route reached the same platform, whatever that train's service date. A platform serves one direction, so trains going opposite ways never count as following each other. It is null for the first train there, when the train before came more than an hour earlier, which is a break in service rather than a wait, and when another train could have arrived between the two unseen. Such a train is one whose arrival time there is unknown, up to 30 minutes after its last report, since a train silent for longer has left service.

### 5. Match to CTA's schedule

Train Tracker's lines are CTA's schedule route IDs in lower case, and its stations and platforms are the schedule's stop IDs, so each is matched as it is. A trip's direction is the one most of its platforms give, counting only platforms its route's scheduled trips use in one direction. Trains can use either track at a few stations, so one platform can disagree with the rest of a trip. The direction is null when none of the trip's platforms has one direction, or when two directions tie.

Nothing in CTA's schedule names a run, so `trip_id` and `scheduled_travel_time` are always null, as for buses.

### 6. Check before storing

The rail file must pass the same checks as the bus file before it is stored, and the day's earlier file is kept when it doesn't.

## What we never guess

Where the feeds can't support a value, it is null. A null means "not known", never "zero" or "didn't happen". Each rule below is explained where it happens, and this list gathers them in one place.

- **Which scheduled trip a vehicle ran.** No ID in either feed names it, and matching by timetable would pin a late vehicle to the next trip. So `trip_id` and `scheduled_travel_time` are always null. See [buses](#7-match-to-ctas-schedule) and [trains](#5-match-to-ctas-schedule).
- **When a train left a station.** Train Tracker doesn't show it, so trains have no departure or dwell times. See [trains](#4-work-out-travel-times-and-headways).
- **How long a bus waited at a stop it wasn't seen at.** A bus can arrive, load and leave between pings, so dwell is only given when two pings saw the bus at the stop. See [buses](#5-time-each-stop).
- **A time across a long gap or a jump.** A stop between two pings or reports more than 2 minutes apart, or between two bus pings further apart than a bus could go, has no time. See [buses](#5-time-each-stop) and [trains](#3-find-each-arrival).
- **A time when a train's reports contradict themselves.** A station a train flickers past, or the arrival just before its run number seems to move to another train, has no time. See [trains](#3-find-each-arrival).
- **A headway past a vehicle no one saw.** When another vehicle could have come between the two unseen, the true headway would be shorter, so it is null. See [buses](#6-work-out-travel-times-and-headways) and [trains](#4-work-out-travel-times-and-headways).
- **An ID the schedule doesn't have.** A route, stop, platform or direction the day's schedule doesn't match is null, and the row keeps its times.
- **A direction the schedule doesn't give.** On lines where CTA's schedule gives both ways the same `direction_id`, the rows keep it rather than one worked out from the feeds. See [Known limits](#known-limits).
- **Arrivals of Yellow Line trains.** Train Tracker drops them before their next station moves on, so none can be seen, and none are made up. See [Known limits](#known-limits).
- **Where a train is.** Train Tracker gives each train a map position, but those positions jump about, with over a thousand stray ones a day on the Blue Line alone. They are never used. Only the station a train names is.

## How the archive checks itself

Besides the rules every file must pass before it is stored (see [buses](#8-check-before-storing) and [trains](#6-check-before-storing)), each night compares the bus journeys seen with the trips CTA's schedule planned.

Bus Tracker doesn't say which scheduled trip a bus is running, so the two can't be matched one by one. Instead, each route and direction is split into blocks of 3 hours, from 3 a.m. to 3 a.m. the next day, and each block counts the trips the schedule starts in it and the journeys seen starting in it. A journey counts only when it has a route, a direction and a time at 5 or more stops, so a fragment of a journey doesn't count as a trip. A block's seen trips are the smaller of its two counts, so an extra or split journey never makes up for a trip that wasn't seen. The day's share is its seen trips over its scheduled trips.

On December 4, 2026, 17,927 of 19,295 scheduled bus trips were seen, or 92.9 percent. A trip can be missing because collection missed it or because CTA didn't run it, and the count can't tell those apart. There is no such count for trains yet.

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
- **A run's last station can be missing.** An arrival is seen only when a train's next station moves on. When a run number leaves the feed and doesn't come back in the days read, the station it last named has no row.
- **A run number can move to another train unseen.** A trip is split only when its run seems to go back over stations it passed. A run number that moves to a train further ahead can't be seen, so one trip can hold two trains.
- **A headway after an overnight shutdown is null.** On lines that stop overnight, the first train of the morning at each platform has no headway, since the gap is a break in service rather than a wait.

## Every rule and number

Every number the rules in this guide use, in plain words, beside the file and the line of code that sets it.

| Rule                                                                                    | Set in                                                                                                                                        | Code                                                                 |
| --------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| **Collection**                                                                          |                                                                                                                                               |                                                                      |
| Bus positions are polled every 30 seconds                                               | [collector.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/collector.py)           | `Feed.BUS_VEHICLES: timedelta(seconds=30),`                          |
| … and so are train positions                                                            | [collector.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/collector.py)           | `Feed.TRAIN_POSITIONS: timedelta(seconds=30),`                       |
| One Bus Tracker call asks for at most 10 routes or patterns                             | [feeds.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/feeds.py)                   | `MAX_IDS_PER_CALL = 10`                                              |
| A call times out after 10 seconds without progress                                      | [fetch.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/fetch.py)                   | `TIMEOUT_SECONDS = 10.0`                                             |
| A pattern whose calls fail on 3 polls isn't asked for again that day                    | [patterns.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/patterns.py)             | `MAX_FAILED_POLLS = 3`                                               |
| Saved answers are copied to cloud storage every 5 minutes                               | [chicago-lamp-uploader.timer](https://github.com/seankim658/chicago-lamp/blob/main/deploy/chicago-lamp-uploader.timer)                        | `OnCalendar=*:0/5`                                                   |
| A copy on the server is deleted once stored and over 7 days old                         | [buffer_cleanup.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/buffer_cleanup.py) | `KEEP_FOR = timedelta(days=7)`                                       |
| CTA's schedule is downloaded every 6 hours                                              | [chicago-lamp-gtfs.timer](https://github.com/seankim658/chicago-lamp/blob/main/deploy/chicago-lamp-gtfs.timer)                                | `OnCalendar=00/6:17`                                                 |
| Each day is packed and inferred at 3:07 a.m. the next morning                           | [chicago-lamp-compact.timer](https://github.com/seankim658/chicago-lamp/blob/main/deploy/chicago-lamp-compact.timer)                          | `OnCalendar=*-*-* 03:07:00 America/Chicago`                          |
| Each night redoes the last 3 days, to catch late answers                                | [dates.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-compact/src/lamp_compact/dates.py)                       | `RECENT_DATES = 3`                                                   |
| **Alerts**                                                                              |                                                                                                                                               |                                                                      |
| The health check runs every 2 minutes                                                   | [chicago-lamp-health.timer](https://github.com/seankim658/chicago-lamp/blob/main/deploy/chicago-lamp-health.timer)                            | `OnCalendar=*:0/2`                                                   |
| A feed alerts after 10 minutes with no fully successful poll                            | [health.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/health.py)                 | `MAX_GAP = timedelta(minutes=10)`                                    |
| A feed alerts when over 10 percent of its calls fail                                    | [partial_outage.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/partial_outage.py) | `MAX_LOST_PERCENT = 10`                                              |
| … counting the calls of 15 minutes                                                      | [partial_outage.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/partial_outage.py) | `WINDOW = timedelta(minutes=15)`                                     |
| … leaving out the newest minute, whose retries may be under way                         | [partial_outage.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/partial_outage.py) | `SETTLE = timedelta(minutes=1)`                                      |
| A saved answer alerts when not stored within 2 hours                                    | [upload_overdue.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/upload_overdue.py) | `MAX_UPLOAD_WAIT = timedelta(hours=2)`                               |
| The server alerts with under 10 GB of free disk                                         | [health.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/health.py)                 | `MIN_FREE_BYTES = 10 * 10**9`                                        |
| The schedule download alerts after 24 hours without success                             | [stage_age.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/stage_age.py)           | `GTFS_FETCH = Stage("gtfs", "fetch", timedelta(hours=24))`           |
| Packing alerts after 26 hours without a successful night                                | [stage_age.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/stage_age.py)           | `COMPACT_RUN = Stage("compact", "nightly run", timedelta(hours=26))` |
| Inference alerts after 26 hours without a successful night                              | [stage_age.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-collector/src/lamp_collector/stage_age.py)           | `INFER_RUN = Stage("infer", "nightly run", timedelta(hours=26))`     |
| **Buses**                                                                               |                                                                                                                                               |                                                                      |
| More than 30 minutes between pings starts a new journey                                 | [trips.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/trips.py)                           | `OUT_OF_SERVICE_MINUTES = 30`                                        |
| A fall of more than 2,500 feet back along a pattern starts a new journey                | [trips.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/trips.py)                           | `RESTART_FEET = 2500`                                                |
| … unless the next ping undoes it within 2 minutes                                       | [trips.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/trips.py)                           | `GLITCH_SECONDS = 120`                                               |
| A ping within 100 feet of a stop puts the bus at the stop                               | [crossings.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/crossings.py)                   | `STOP_RADIUS_FEET = 100`                                             |
| A stop between pings more than 2 minutes apart has no time                              | [crossings.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/crossings.py)                   | `GAP_LIMIT_SECONDS = 120`                                            |
| A stop between pings further apart than 60 miles an hour (88 feet a second) has no time | [crossings.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/crossings.py)                   | `SPEED_LIMIT_FEET_PER_SECOND = 88`                                   |
| Trip coverage counts in blocks of 3 hours                                               | [trip_coverage.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/trip_coverage.py)           | `BLOCK_HOURS = 3`                                                    |
| … from 3 a.m. to 3 a.m. the next day                                                    | [trip_coverage.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/trip_coverage.py)           | `DAY_START_HOUR = 3`                                                 |
| … counting journeys with a time at 5 or more stops                                      | [trip_coverage.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/trip_coverage.py)           | `MIN_TIMED_STOPS = 5`                                                |
| **Trains**                                                                              |                                                                                                                                               |                                                                      |
| More than 30 minutes between reports starts a new trip                                  | [rail_trips.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/rail_trips.py)                 | `OUT_OF_SERVICE_MINUTES = 30`                                        |
| … and limits how long an untimed train can hide another's arrival                       | [rail_headways.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/rail_headways.py)           | `from .rail_trips import OUT_OF_SERVICE_MINUTES`                     |
| A destination change from "Loop" stays within a trip                                    | [rail_trips.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/rail_trips.py)                 | `LOOP_DESTINATION = "Loop"`                                          |
| A run naming a platform again after 2 or more other stations starts a new trip          | [rail_trips.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/rail_trips.py)                 | `HAVING count(DISTINCT v.station) >= 2`                              |
| An arrival between reports more than 2 minutes apart has no time                        | [rail_arrivals.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/rail_arrivals.py)           | `GAP_LIMIT_SECONDS = 120`                                            |
| A headway over 1 hour is a break in service, and null                                   | [rail_headways.py](https://github.com/seankim658/chicago-lamp/blob/main/packages/stages/lamp-infer/src/lamp_infer/rail_headways.py)           | `LONG_GAP_MINUTES = 60`                                              |
