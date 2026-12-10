/**
 * The three made-up runs the train-arrival figure can show: an ordinary
 * arrival, a gap too long to time, and a flicker. Station names are letters,
 * not real stations.
 */

import { clock } from './stop-timing.ts';
import { arrivalsOf, type Arrival, type Report } from './train-arrivals.ts';

export interface TrainExample {
	readonly id: 'arrival' | 'gap' | 'flicker';
	readonly label: string;
	/** The label on a phone, where three tabs share one row. */
	readonly shortLabel: string;
	readonly reports: readonly Report[];
	readonly arrivals: readonly Arrival[];
}

function example(
	id: TrainExample['id'],
	label: string,
	shortLabel: string,
	pairs: [number, string][]
): TrainExample {
	const reports = pairs.map(([seconds, station]) => ({ seconds, station }));
	return { id, label, shortLabel, reports, arrivals: arrivalsOf(reports) };
}

export const TRAIN_EXAMPLES: readonly TrainExample[] = [
	example('arrival', 'A train arrives', 'Arrival', [
		[0, 'B'],
		[31, 'B'],
		[62, 'B'],
		[89, 'C'],
		[121, 'C'],
		[150, 'C'],
		[178, 'D']
	]),
	example('gap', 'A long gap', 'Long gap', [
		[0, 'B'],
		[30, 'B'],
		[165, 'C'],
		[178, 'C']
	]),
	example('flicker', 'A flicker', 'Flicker', [
		[0, 'B'],
		[30, 'B'],
		[59, 'C'],
		[88, 'B'],
		[118, 'B'],
		[147, 'C'],
		[176, 'C']
	])
];

/** What the chart shows, in words, for a screen reader. */
export function describeRun(item: TrainExample): string {
	const parts = item.arrivals.map((arrival) => describeArrival(item.reports, arrival));
	return `${item.reports.length} reports. ${parts.join(' ')}`;
}

function describeArrival(reports: readonly Report[], arrival: Arrival): string {
	const before = clock(reports[arrival.before].seconds);
	const after = clock(reports[arrival.after].seconds);
	if (arrival.flickered) {
		return `The next station went to ${arrival.station} at ${before} and straight back, so ${arrival.station} keeps a row with no time.`;
	}
	if (arrival.time === null) {
		const gap = clock(reports[arrival.after].seconds - reports[arrival.before].seconds);
		return `The reports either side of the arrival at ${arrival.station}, at ${before} and ${after}, are ${gap} apart, more than 2 minutes, so it has no time.`;
	}
	return `The train reached ${arrival.station} between the reports at ${before} and ${after}, at ${clock(arrival.time)}, halfway between.`;
}
