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

Every attempt at a call also gets a row in a coverage log: when it was asked, when CTA answered, and how it went.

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

## Times

Every time says how it was found, as one of the methods in the data dictionary's [Time methods](data-dictionary.md#time-methods) table. A time is null, rather than guessed, when the reports can't support it.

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
