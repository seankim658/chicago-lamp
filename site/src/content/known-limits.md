<script>
	import LimitFigure from '#lib/docs/figures/LimitFigure.svelte';
</script>

# Known limits

**Not every scheduled trip is in the files.** A trip is missing when collection missed it or when CTA didn't run it, and the data can't tell those apart.

## Buses

These come from how Bus Tracker reports buses. The three that give false times are rare.

- **A first stop's dwell includes layover.** A bus waiting at the start of its route before leaving shows a long dwell at its first stop.
- **A headway after a long gap in service is kept.** It is the true wait a rider at the stop would have had.
- **An arrival after a position jump can be early.** Bus Tracker sometimes reports a bus far ahead of where it is, then repeats that position for a few minutes. When that position is at a stop, the stop's `observed` arrival is the time of the jump, before the bus got there.
- **A departure from a frozen position can be late.** Bus Tracker sometimes repeats a bus's position while it keeps moving, then catches up all at once. When that position is at a stop, the stop's `observed` departure is the last repeat, after the bus left.
- **A bus that starts its trip away from its route can show a false first stop time.** Bus Tracker reports such a bus at the first stop until it reaches its route. Its first stop then gets an `observed` arrival and departure, though the bus wasn't there, and the stops it skipped have no times.

<LimitFigure />

## Trains

These come from how Train Tracker reports trains and how CTA's schedule describes its lines.

- **Travel times include holds.** CTA sometimes holds trains between stations, most often late at night. A held train can go many minutes without a report, and the travel time to its next station includes the whole hold.
- **Stations a line runs through without stopping have no events.** Purple Line express trains name the Red and Brown Line stations they pass, and those give no rows.
- **A train sent off its line keeps only its line's stations.** On weekdays CTA moves some trains between lines around the rush hours, such as Orange Line trains to Kimball and Brown Line trains to Midway. Such a train keeps its own line's `route_id`, and has rows only at stations its line stops at. Orange Line trains going to Kimball use Loop platforms their line never uses, so they have no `direction_id`.
- **The Yellow Line has no events.** Train Tracker shows a Yellow Line train only while it heads for Oakton-Skokie, and drops it once it leaves for Howard or Dempster-Skokie. Its next station never moves on, so no arrival can be seen.
- **Five lines have one direction.** CTA's schedule counts a Brown, Orange, Pink or Purple Line trip out round the Loop and back as one trip in one direction, so every trip of those lines has the same `direction_id`. Purple Line trips between Linden and Howard, and every Yellow Line trip, have that same `direction_id` whichever way they go. Use `stop_id`, which names one platform, to tell the two ways apart.
- **Purple Line trains reach the Loop only on weekdays.** Express trips run in the weekday rush hours, so at other times Purple Line trips run only between Linden and Howard.
- **Jarvis is seldom named.** Train Tracker rarely names Jarvis as a Purple Line train's next station, so few trips have a row there.
- **A run's last station can be missing.** An arrival is seen only when a train's next station moves on. When a run number leaves the feed and doesn't come back in the days read, the station it last named has no row.
- **A run number can move to another train unseen.** A trip is split only when its run seems to go back over stations it passed. A run number that moves to a train further ahead can't be seen, so one trip can hold two trains.
- **A headway after an overnight shutdown is null.** On lines that stop overnight, the first train of the morning at each platform has no headway, since the gap is a break in service rather than a wait.
