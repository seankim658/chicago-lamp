/**
 * The three made-up nights and mornings the train headway figure can show,
 * one for each way a headway is kept or left null, with what the figure says
 * about each. Station names are letters, not real stations.
 */

import { minutesText, timeOfDay } from './headway-examples.ts';
import type { Span } from './spans.ts';
import type { Report } from './train-arrivals.ts';
import {
	trainHeadwaysAt,
	type NoTrainHeadway,
	type TrainHeadwayRow,
	type TrainRun
} from './train-headways.ts';

/** The station whose platform the headways are measured at. */
export const PLATFORM = 'C';

export interface TrainHeadwayExample {
	readonly id: 'seen' | 'unseen' | 'long';
	readonly label: string;
	/** The label on a phone, where three tabs share one row. */
	readonly shortLabel: string;
	/** The stretches of time the chart draws. A long gap is drawn in two, with a break between. */
	readonly spans: readonly Span[];
	readonly runs: readonly TrainRun[];
	readonly rows: readonly TrainHeadwayRow[];
}

/** A run heading for B, then C, then D, reporting every 30 seconds from the given time of day. */
function run(name: string, start: number): TrainRun {
	const reports: Report[] = [];
	for (let offset = 0; offset <= 390; offset += 30) {
		const station = offset < 120 ? 'B' : offset < 270 ? 'C' : 'D';
		reports.push({ seconds: start + offset, station });
	}
	return { run: name, route: 'Red', reports };
}

/** The same run with no reports strictly between two offsets from its start. */
function withGap(item: TrainRun, from: number, to: number): TrainRun {
	const start = item.reports[0].seconds;
	const reports = item.reports.filter(
		(report) => report.seconds - start <= from || report.seconds - start >= to
	);
	return { ...item, reports };
}

function at(hours: number, minutes: number, seconds = 0): number {
	return hours * 3600 + minutes * 60 + seconds;
}

function example(
	id: TrainHeadwayExample['id'],
	labels: [string, string],
	spans: readonly Span[],
	runs: TrainRun[]
): TrainHeadwayExample {
	const rows = trainHeadwaysAt(runs, PLATFORM);
	return { id, label: labels[0], shortLabel: labels[1], spans, runs, rows };
}

const MORNING: readonly Span[] = [[at(8, 0), at(8, 40)]];

export const TRAIN_HEADWAY_EXAMPLES: readonly TrainHeadwayExample[] = [
	example('seen', ['All seen', 'All seen'], MORNING, [
		run('401', at(8, 1, 45)),
		run('402', at(8, 9, 45)),
		run('403', at(8, 18, 45)),
		run('404', at(8, 26, 45))
	]),
	example('unseen', ['A train unseen', 'Unseen'], MORNING, [
		run('401', at(8, 1, 45)),
		withGap(run('402', at(8, 9, 45)), 180, 330),
		run('403', at(8, 18, 45)),
		run('404', at(8, 26, 45))
	]),
	example(
		'long',
		['A long gap', 'Long gap'],
		[
			[at(1, 0), at(1, 15)],
			[at(4, 25), at(4, 50)]
		],
		[run('401', at(1, 1, 45)), run('402', at(4, 26, 45)), run('403', at(4, 36, 45))]
	)
];

/** Why a row has no headway, in the words the figure's table uses. */
export function trainReasonText(example: TrainHeadwayExample, reason: NoTrainHeadway): string {
	switch (reason) {
		case 'no time':
			return 'No time at the platform';
		case 'first at the platform':
			return 'First at the platform';
		case 'after a long gap':
			return 'More than an hour after the train before';
		case 'unseen train between':
			return `Run ${untimedRun(example)} could have arrived between, unseen`;
	}
}

function untimedRun(example: TrainHeadwayExample): string {
	const untimed = example.rows.find((row) => row.arrival === null);
	if (untimed === undefined) {
		throw new RangeError(`example ${example.id} has no run without a time at the platform`);
	}
	return untimed.run;
}

/** What the chart shows, in words, for a screen reader. */
export function describeTrains(example: TrainHeadwayExample): string {
	return example.rows
		.map((row) => {
			if (row.arrival === null) {
				return `Run ${row.run} has no time at the platform.`;
			}
			const reached = `Run ${row.run} reaches the platform at ${timeOfDay(row.arrival)}`;
			if (row.headway !== null) {
				return `${reached}, ${minutesText(row.headway)} after the train before.`;
			}
			const why = row.reason === null ? '' : trainReasonText(example, row.reason);
			return `${reached}, with no headway: ${why.charAt(0).toLowerCase()}${why.slice(1)}.`;
		})
		.join(' ');
}
