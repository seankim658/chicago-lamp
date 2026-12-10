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
	type Journey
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

/** Start hours spread evenly through each block, so many in the first, so many in the next. */
function spread(counts: readonly number[]): number[] {
	const starts: number[] = [];
	counts.forEach((count, index) => {
		for (let item = 0; item < count; item += 1) {
			starts.push(DAY_START_HOUR + index * BLOCK_HOURS + ((item + 0.5) * BLOCK_HOURS) / count);
		}
	});
	return starts;
}

function journeys(counts: readonly number[], fragmentStarts: readonly number[] = []): Journey[] {
	const full = spread(counts).map((start) => ({
		start,
		timedStops: 12,
		hasRouteAndDirection: true
	}));
	const fragments = fragmentStarts.map((start) => ({
		start,
		timedStops: 3,
		hasRouteAndDirection: true
	}));
	return [...full, ...fragments];
}

function example(
	id: CoverageExample['id'],
	labels: [string, string],
	seenJourneys: Journey[],
	failingFrom: number | null = null
): CoverageExample {
	const blocks = coverageBlocks(spread(SCHEDULED), seenJourneys);
	return { id, label: labels[0], shortLabel: labels[1], blocks, failingFrom };
}

export const COVERAGE_EXAMPLES: readonly CoverageExample[] = [
	example('full', ['A full day', 'Full day'], journeys([3, 7, 5, 5, 6, 6, 4, 2])),
	example('fail', ['Collection fails', 'Fails'], journeys([3, 7, 1, 5, 6, 7, 4, 2]), 9),
	example('split', ['A journey splits', 'Splits'], journeys([3, 8, 4, 5, 6, 7, 4, 2], [16.2]))
];

export interface CoverageCell {
	readonly label: string;
	readonly value: string;
}

export function coverageReadout(example: CoverageExample): CoverageCell[] {
	const { scheduled, seen } = dayShare(example.blocks);
	return [
		{ label: 'Scheduled', value: String(scheduled) },
		{ label: 'Seen', value: String(seen) },
		{ label: 'Share', value: `${Math.round((100 * seen) / scheduled)}%` }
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
	const { scheduled, seen } = dayShare(example.blocks);
	const short = example.blocks
		.filter((block) => block.seen < block.scheduled)
		.map(
			(block) => `${block.seen} of ${block.scheduled} trips from ${blockHours(block.startHour)}`
		);
	const extras = example.blocks.reduce((sum, block) => sum + block.extras, 0);
	const fragments = example.blocks.reduce((sum, block) => sum + block.fragments, 0);
	const sentences = [
		`One route and direction over one service date, in eight blocks of 3 hours.`,
		`Every block's trips are seen except ${short.join(' and ')}.`
	];
	if (example.failingFrom !== null) {
		sentences.push(`Collection was failing from ${blockHours(example.failingFrom)}.`);
	}
	if (extras > 0) {
		sentences.push(`${extras} extra journey, from a split, makes up for nothing.`);
	}
	if (fragments > 0) {
		sentences.push(`${fragments} fragment, with too few timed stops, doesn't count.`);
	}
	sentences.push(`${seen} of ${scheduled} trips are seen.`);
	return sentences.join(' ');
}
