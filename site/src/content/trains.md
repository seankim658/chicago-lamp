<script>
	import StepList from '#lib/docs/StepList.svelte';
	import TrainArrivalFigure from '#lib/docs/figures/TrainArrivalFigure.svelte';
	import TrainHeadwayFigure from '#lib/docs/figures/TrainHeadwayFigure.svelte';
</script>

# Trains, step by step

Each night, one service date of train reports becomes one file of rail events, with a row for each trip at each station it arrived at. A report is one position Train Tracker gave for one train.

<StepList />

## 1. Gather the day's reports

A train trip's service date is the Chicago date of its first report, since CTA's rail schedule starts each day at midnight. Reports are read from the day before, the day itself and the day after, so a trip running past midnight is whole, and one already under way at midnight keeps the date it started on. A report seen in polls on both sides of midnight is kept once.

Every time comes from the time Train Tracker stamped on a report, not from when it was polled. A report is often several seconds old by the time it is polled, so poll times would make every arrival late.

A report without a line, run number, time or next station can't place a train, so it is left out.

## 2. Split runs into trips

Train Tracker names each train by its line and run number, but a run number names a train's work for part of a day, not one trip. So each run is split into trips, each one journey from one end of its line to the other. A new trip starts between two reports of a run when:

- the destination changes
- more than 30 minutes pass between them
- the run names again a platform it left two or more stations before

The last cut is there because Train Tracker can move a run number from one train to another. A run seen going back over stations it had passed is a different train from there on.

Brown, Orange, Pink and Purple Line express trips out round the Loop and back are one trip each, as CTA's schedule counts them. Their destination changes from "Loop" partway round, and that change doesn't start a new trip. Train Tracker's direction flag alone never starts one either, since on some lines it flips with no change of destination.

## 3. Find each arrival

Train Tracker names the station each train is heading for, and moves that on to the following station as the train reaches it. Each change of a train's next station is an arrival at the station it named before, at the platform it named. Its time is halfway between the two reports either side of the change, so it can be off by up to half the gap between them, which is at most a minute.

<TrainArrivalFigure />

A station arrival has no time in three cases.

- **The reports either side are more than 2 minutes apart.**
- **The train flickered.** Train Tracker sometimes names the station after next, then goes back. Neither change says when the train reached anything, so the station it skipped to keeps its row with no time, and the station before takes its time from the change that finally leaves it.
- **The run seems to go back.** The arrival just before a split at a repeated platform (step 2) has no time, since the run number may have moved to another train there.

A train also names stations its line runs through without stopping, such as the Red and Brown Line stations a Purple Line express passes. An arrival at a station no trip of its route stops at is left out.

## 4. Work out travel times and headways

- **Travel time** runs from the trip's arrival at its previous station to its arrival at this one, so it includes the stop at the previous station. Train Tracker doesn't show when a train leaves, so trains have no departure or dwell times.
- **Headway** is the time since the train before on the same route reached the same platform, whatever that train's service date. A platform serves one direction, so trains going opposite ways never count as following each other. It is null for the first train there, when the train before came more than an hour earlier, which is a break in service rather than a wait, and when another train could have arrived between the two unseen. Such a train is one whose arrival time there is unknown, up to 30 minutes after its last report, since a train silent for longer has left service.

<TrainHeadwayFigure />

## 5. Match to CTA's schedule

Train Tracker's lines are CTA's schedule route IDs in lower case, and its stations and platforms are the schedule's stop IDs, so each is matched as it is. A trip's direction is the one most of its platforms give, counting only platforms its route's scheduled trips use in one direction. Trains can use either track at a few stations, so one platform can disagree with the rest of a trip. The direction is null when none of the trip's platforms has one direction, or when two directions tie.

Nothing in CTA's schedule names a run, but CTA's GTFS-Realtime feed names the trip each run is on. A trip takes the trip the feed named most often for its run number on its line between the trip's first and last timed arrivals, as a bus journey does. The same run number can be in service on two lines at once, so the line must match too. A trip keeps no trip when no position names one, when two trips are named equally often, when the named trip isn't in the day's schedule or runs another route, or when fewer than half of the platforms the trip has times at are on the named trip, as when the feed names the run's trip in the other direction. Each station then gets `scheduled_arrival_time`, counted from the start of the trip's service date, `scheduled_travel_time`, the scheduled time from the previous station's arrival to this one's, and `arrival_delay_seconds`, how late the train arrived against the schedule. It also gets `scheduled_headway_seconds`, the scheduled time since the train due there before it on the same line, to set beside the headway measured. Every train the schedule runs counts, even one that was cancelled, and a train due more than an hour after the one before has none, since that is a break in service.

## 6. Check before storing

The rail file must pass the same checks as the bus file before it is stored, and the day's earlier file is kept when it doesn't.
