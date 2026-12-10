/**
 * The rule the guide gives for counting a service date's bus trips seen
 * against the trips the schedule planned, applied to made-up trips so the
 * figure can show each outcome. The archive's own code is in Python. This copy
 * only draws the figure and never touches real data. It covers one route and
 * direction, which the archive counts each of separately.
 */

/** Where Bus Tracker's service date begins and ends, in hours after midnight. */
export const DAY_START_HOUR = 3;
export const BLOCK_HOURS = 3;
const BLOCKS = 8;
/** A journey with a time at fewer stops than this is a fragment. */
export const MIN_TIMED_STOPS = 5;

export interface Journey {
	/** Hours after the service date's midnight it starts at, past 24 after the next midnight. */
	readonly start: number;
	/** How many stops it has a time at. */
	readonly timedStops: number;
	readonly hasRouteAndDirection: boolean;
}

export interface CoverageBlock {
	readonly startHour: number;
	readonly scheduled: number;
	/** Journeys that count, starting in the block. */
	readonly observed: number;
	/** The smaller of the scheduled trips and the journeys that count. */
	readonly seen: number;
	/** Journeys that count beyond the block's scheduled trips, which make up for nothing. */
	readonly extras: number;
	/** Journeys with a route and direction but too few timed stops to count. */
	readonly fragments: number;
}

/** The service date's blocks, given each scheduled trip's start hour and the journeys seen. */
export function coverageBlocks(
	scheduledStarts: readonly number[],
	journeys: readonly Journey[]
): CoverageBlock[] {
	checkStarts(scheduledStarts);
	const blocks: CoverageBlock[] = [];
	for (let index = 0; index < BLOCKS; index += 1) {
		const scheduled = scheduledStarts.filter((start) => blockOf(start) === index).length;
		const inBlock = journeys.filter(
			(item) => item.hasRouteAndDirection && blockOf(item.start) === index
		);
		const observed = inBlock.filter((item) => item.timedStops >= MIN_TIMED_STOPS).length;
		const seen = Math.min(scheduled, observed);
		const startHour = DAY_START_HOUR + index * BLOCK_HOURS;
		const fragments = inBlock.length - observed;
		blocks.push({ startHour, scheduled, observed, seen, extras: observed - seen, fragments });
	}
	return blocks;
}

/** The day's seen trips over its scheduled trips. */
export function dayShare(blocks: readonly CoverageBlock[]): { scheduled: number; seen: number } {
	let scheduled = 0;
	let seen = 0;
	for (const block of blocks) {
		scheduled += block.scheduled;
		seen += block.seen;
	}
	return { scheduled, seen };
}

function checkStarts(starts: readonly number[]): void {
	for (const start of starts) {
		if (blockOf(start) === null) {
			throw new RangeError(
				`a scheduled trip must start between 3 and 27 hours after midnight, got ${start}`
			);
		}
	}
}

function blockOf(hour: number): number | null {
	const index = Math.floor((hour - DAY_START_HOUR) / BLOCK_HOURS);
	return index >= 0 && index < BLOCKS ? index : null;
}
