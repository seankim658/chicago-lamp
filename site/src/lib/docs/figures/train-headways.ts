/**
 * The rule the guide gives for a train's headway at a platform, applied to
 * made-up runs so the figure can show each outcome. The archive's own code is
 * in Python. This copy only draws the figure and never touches real data.
 *
 * Each station in this copy has one platform, so a platform is named by its
 * station.
 */

import { arrivalsOf, type Report } from './train-arrivals.ts';

export interface TrainRun {
	/** The run number, which in this copy also names the run's one trip. */
	readonly run: string;
	readonly route: string;
	/** Seconds are the time of day. */
	readonly reports: readonly Report[];
}

export type NoTrainHeadway =
	'no time' | 'first at the platform' | 'after a long gap' | 'unseen train between';

export interface TrainHeadwayRow {
	readonly run: string;
	/** Null when the reports can't say when the train arrived. */
	readonly arrival: number | null;
	/**
	 * The earliest and latest the train could have arrived, which are the same
	 * once it has a time.
	 */
	readonly window: readonly [number, number];
	/** When the train before on the same route reached the platform, or null when none did. */
	readonly previous: number | null;
	/** Seconds since the train before arrived, or null for the reason given. */
	readonly headway: number | null;
	readonly reason: NoTrainHeadway | null;
}

/** A wait longer than this between two trains is a break in service, not a headway. */
export const LONG_GAP_SECONDS = 60 * 60;
/** A train silent for longer than this after its last report has left service. */
export const SILENT_SECONDS = 30 * 60;

interface PlatformArrival {
	readonly run: TrainRun;
	readonly arrival: number | null;
	readonly window: readonly [number, number];
}

/** One row for each arrival at the platform, run by run in the order given. */
export function trainHeadwaysAt(runs: readonly TrainRun[], platform: string): TrainHeadwayRow[] {
	const arrivals = runs.flatMap((run) => platformArrivals(run, platform));
	const previous = previousArrivals(arrivals);
	return arrivals.map((item) => {
		const before = previous.get(item) ?? null;
		const reason = noHeadway(item, before, arrivals);
		const headway =
			reason === null && before !== null && item.arrival !== null
				? item.arrival - before.arrival
				: null;
		return {
			run: item.run.run,
			arrival: item.arrival,
			window: item.window,
			previous: before?.arrival ?? null,
			headway,
			reason
		};
	});
}

function platformArrivals(run: TrainRun, platform: string): PlatformArrival[] {
	return arrivalsOf(run.reports)
		.filter((arrival) => arrival.station === platform)
		.map((arrival) => {
			const lastBefore = run.reports[arrival.before].seconds;
			const firstAfter = run.reports[arrival.after].seconds;
			const window: readonly [number, number] =
				arrival.time === null
					? [lastBefore, Math.min(firstAfter, lastBefore + SILENT_SECONDS)]
					: [arrival.time, arrival.time];
			return { run, arrival: arrival.time, window };
		});
}

interface Timed {
	readonly item: PlatformArrival;
	readonly arrival: number;
}

/** Each timed arrival, mapped to the one before it on the same route, whatever its service date. */
function previousArrivals(arrivals: readonly PlatformArrival[]): Map<PlatformArrival, Timed> {
	const timed: Timed[] = [];
	for (const item of arrivals) {
		if (item.arrival !== null) {
			timed.push({ item, arrival: item.arrival });
		}
	}
	timed.sort((a, b) => a.arrival - b.arrival || a.item.run.run.localeCompare(b.item.run.run));
	const previous = new Map<PlatformArrival, Timed>();
	const latest = new Map<string, Timed>();
	for (const entry of timed) {
		const before = latest.get(entry.item.run.route);
		if (before !== undefined) {
			previous.set(entry.item, before);
		}
		latest.set(entry.item.run.route, entry);
	}
	return previous;
}

function noHeadway(
	item: PlatformArrival,
	before: Timed | null,
	arrivals: readonly PlatformArrival[]
): NoTrainHeadway | null {
	if (item.arrival === null) {
		return 'no time';
	}
	if (before === null) {
		return 'first at the platform';
	}
	if (item.arrival - before.arrival > LONG_GAP_SECONDS) {
		return 'after a long gap';
	}
	const between: readonly [number, number] = [before.arrival, item.arrival];
	const unseen = arrivals.some(
		(other) =>
			other.arrival === null &&
			other.run.route === item.run.route &&
			other.run !== item.run &&
			other.run !== before.item.run &&
			other.window[0] <= between[1] &&
			other.window[1] >= between[0]
	);
	return unseen ? 'unseen train between' : null;
}
