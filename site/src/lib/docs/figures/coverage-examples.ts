/**
 * The three made-up service dates the coverage figure can show, for one route
 * and direction, with what the figure says about each.
 */

import {
	BLOCK_HOURS,
	coverageBlocks,
	dayShare,
	DAY_START_HOUR,
	type CoverageBlock,
	type ScheduledTrip
} from './trip-coverage.ts';

export interface CoverageExample {
	readonly id: 'full' | 'fail' | 'split';
	readonly label: string;
	/** The label on a phone, where three tabs share one row. */
	readonly shortLabel: string;
	readonly blocks: readonly CoverageBlock[];
	/** The block collection was failing in, by its start hour, or null on a day it never failed. */
	readonly failingFrom: number | null;
}

/** The trips the schedule starts in each block, the same every day of the examples. */
const SCHEDULED = [3, 7, 5, 5, 6, 7, 4, 2];

/** A change to one trip, given by its block and its place among the block's trips. */
interface TripChange {
	readonly block: number;
	readonly position: number;
	readonly change: Partial<ScheduledTrip>;
}

/** The trip CTA cancels every day of the examples, the last of the 6 p.m. block. */
const CANCELLED: TripChange = { block: 5, position: 6, change: { journeys: [], cancelled: true } };

/** Each block's trips spread evenly through it, every one seen unless a change says otherwise. */
function day(changes: readonly TripChange[]): ScheduledTrip[] {
	const trips: ScheduledTrip[] = [];
	SCHEDULED.forEach((count, block) => {
		for (let position = 0; position < count; position += 1) {
			const start = DAY_START_HOUR + block * BLOCK_HOURS + ((position + 0.5) * BLOCK_HOURS) / count;
			const found = changes.find((item) => item.block === block && item.position === position);
			trips.push({ start, journeys: [12], cancelled: false, ...found?.change });
		}
	});
	return trips;
}

/** Trips no journey was matched to while collection failed from 9 a.m. to noon. */
const MISSED_WHILE_FAILING: TripChange[] = [1, 2, 3, 4].map((position) => ({
	block: 2,
	position,
	change: { journeys: [] }
}));

/** A journey split in two, both halves matched to its trip, and a trip seen only as a fragment. */
const SPLIT_AND_FRAGMENT: TripChange[] = [
	{ block: 1, position: 3, change: { journeys: [7, 6] } },
	{ block: 4, position: 5, change: { journeys: [3] } }
];

function example(
	id: CoverageExample['id'],
	labels: [string, string],
	changes: readonly TripChange[],
	failingFrom: number | null = null
): CoverageExample {
	const blocks = coverageBlocks(day([CANCELLED, ...changes]));
	return { id, label: labels[0], shortLabel: labels[1], blocks, failingFrom };
}

export const COVERAGE_EXAMPLES: readonly CoverageExample[] = [
	example('full', ['A full day', 'Full day'], []),
	example('fail', ['Collection fails', 'Fails'], MISSED_WHILE_FAILING, 9),
	example('split', ['A journey splits', 'Splits'], SPLIT_AND_FRAGMENT)
];

export interface CoverageCell {
	readonly label: string;
	readonly value: string;
}

export function coverageReadout(example: CoverageExample): CoverageCell[] {
	const { scheduled, seen, cancelled } = dayShare(example.blocks);
	return [
		{ label: 'Scheduled', value: String(scheduled) },
		{ label: 'Cancelled', value: String(cancelled) },
		{ label: 'Seen', value: String(seen) },
		{ label: 'Share', value: `${Math.round((100 * seen) / (scheduled - cancelled))}%` }
	];
}

/** A block's hours, such as 9 a.m. to noon. */
export function blockHours(startHour: number): string {
	return `${hourName(startHour)} to ${hourName(startHour + BLOCK_HOURS)}`;
}

function hourName(hour: number): string {
	const clock = hour % 24;
	if (clock === 0) {
		return 'midnight';
	}
	if (clock === 12) {
		return 'noon';
	}
	return clock < 12 ? `${clock} a.m.` : `${clock - 12} p.m.`;
}

/** What the chart shows, in words, for a screen reader. */
export function describeCoverage(example: CoverageExample): string {
	const { scheduled, seen, cancelled } = dayShare(example.blocks);
	const short = example.blocks
		.filter((block) => block.seen < block.scheduled - block.cancelled)
		.map(
			(block) =>
				`${block.seen} of ${block.scheduled - block.cancelled} trips from ${blockHours(block.startHour)}`
		);
	const extras = example.blocks.reduce((sum, block) => sum + block.extras, 0);
	const fragments = example.blocks.reduce((sum, block) => sum + block.fragments, 0);
	const sentences = [
		`One route and direction over one service date, in eight blocks of 3 hours.`,
		short.length === 0
			? 'Every trip not cancelled is seen.'
			: `Every block's trips not cancelled are seen except ${short.join(' and ')}.`
	];
	if (example.failingFrom !== null) {
		sentences.push(`Collection was failing from ${blockHours(example.failingFrom)}.`);
	}
	if (cancelled > 0) {
		sentences.push(`${cancelled} trip, cancelled by CTA, is left out of the share.`);
	}
	if (extras > 0) {
		sentences.push(`${extras} extra journey, from a split, matches a trip already seen.`);
	}
	if (fragments > 0) {
		sentences.push(`${fragments} fragment, with too few timed stops, doesn't see its trip.`);
	}
	sentences.push(`${seen} of ${scheduled - cancelled} trips not cancelled are seen.`);
	return sentences.join(' ');
}
