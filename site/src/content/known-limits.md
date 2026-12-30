<script>
	import LimitFigure from '#lib/docs/figures/LimitFigure.svelte';
</script>

# Known limits

Some scheduled trips are missing from the files. The data cannot show whether collection missed a trip or CTA did not run it.

## Buses

- **First-stop dwell includes layover.** A bus waiting to start its route has a long dwell at the first stop.
- **Headways after service gaps are kept.** They are the actual time between buses.
- **Arrivals can be early after a position jump.** Bus Tracker sometimes reports a bus ahead of its real location and repeats that position for a few minutes. If the position is at a stop, the `observed` arrival is too early. This is rare.
- **Departures can be late after a frozen position.** Bus Tracker sometimes repeats a position while the bus is moving. If the position is at a stop, the `observed` departure is too late. This is rare.
- **Buses that join a route partway have no times before that point.** Bus Tracker reports them at the first stop until they join. Those pings are excluded because their positions are too far from the stop.

<LimitFigure />

## Trains

- **Travel times include holds.** CTA sometimes holds trains between stations, most often late at night.
- **Stations passed without stopping have no rows.** An example is a Purple Line Express train passing Red and Brown Line stations.
- **Trains sent to another line only have rows at their own line's stations.** On weekdays around rush hour, CTA runs some Orange Line trains to Kimball and some Brown Line trains to Midway. They keep their own line's `route_id`. Orange Line trains to Kimball have no `direction_id`.
- **The Yellow Line has no events or trip coverage.** Train Tracker only shows its trains while they head for Oakton-Skokie, so arrivals cannot be detected.
- **Five lines have a single direction.** Every trip on the Brown, Orange, Pink, Purple and Yellow Lines has the same `direction_id` in CTA's schedule. Use `stop_id`, which identifies the platform, to tell directions apart.
- **Purple Line trains reach the Loop only during weekday rush hours.** At other times they run between Linden and Howard.
- **Jarvis has few Purple Line rows.** Train Tracker rarely gives it as a Purple Line train's next station.
- **A run's last station can be missing.** An arrival is only detected when the next station changes. If the run leaves the feed first, there is no row.
- **One trip can contain two trains.** If Train Tracker moves a run number to a train further ahead, the change cannot be detected.
- **Delays can be off by about 24 hours.** GTFS-Realtime occasionally gives a trip the wrong start date. This affects `arrival_delay_seconds`, `start_time` and `scheduled_arrival_time`, but not arrival times.
- **The first headway after an overnight shutdown is null.** This applies to lines that stop overnight.
