# What we never guess

Where the feeds can't support a value, it is null. A null means "not known", never "zero" or "didn't happen". Each rule below is explained where it happens, and this list gathers them in one place.

- **Which scheduled trip a vehicle ran.** A trip comes only from the trip CTA's GTFS-Realtime feed names, never from matching by timetable, which would pin a late vehicle to the next trip. A trip with no clear match keeps none. See [buses](buses.md#7-match-to-ctas-schedule) and [trains](trains.md#5-match-to-ctas-schedule).
- **When a train left a station.** Train Tracker doesn't show it, so trains have no departure or dwell times. See [trains](trains.md#4-work-out-travel-times-and-headways).
- **How long a bus waited at a stop it wasn't seen at.** A bus can arrive, load and leave between pings, so dwell is only given when two pings saw the bus at the stop. See [buses](buses.md#5-time-each-stop).
- **A time across a long gap or a jump.** A stop between two pings or reports more than 2 minutes apart, or between two bus pings further apart than a bus could go, has no time. See [buses](buses.md#5-time-each-stop) and [trains](trains.md#3-find-each-arrival).
- **A stop time from a bus that wasn't at the stop.** A ping counts toward a stop only when the position it reports is near the stop, so a bus that reports its route's start before reaching it gets no time there. See [buses](buses.md#5-time-each-stop).
- **A time when a train's reports contradict themselves.** A station a train flickers past, or the arrival just before its run number seems to move to another train, has no time. See [trains](trains.md#3-find-each-arrival).
- **A headway past a vehicle no one saw.** When another vehicle could have come between the two unseen, the true headway would be shorter, so it is null. See [buses](buses.md#6-work-out-travel-times-and-headways) and [trains](trains.md#4-work-out-travel-times-and-headways).
- **An ID the schedule doesn't have.** A route, stop, platform or direction the day's schedule doesn't match is null, and the row keeps its times.
- **A direction the schedule doesn't give.** On lines where CTA's schedule gives both ways the same `direction_id`, the rows keep it rather than one worked out from the feeds. See [Known limits](known-limits.md).
- **Arrivals of Yellow Line trains.** Train Tracker drops them before their next station moves on, so none can be seen, and none are made up. See [Known limits](known-limits.md).
- **Where a train is.** Train Tracker gives each train a map position, but those positions often jump to stray spots and back. They are never used. Only the station a train names is.
