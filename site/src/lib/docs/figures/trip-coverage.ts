/**
 * The rule the guide gives for counting a service date's scheduled bus trips
 * seen and cancelled, applied to made-up trips so the figure can show each
 * outcome. The archive's own code is in Python. This copy only draws the
 * figure and never touches real data. It covers one route and direction,
 * which the archive counts each of separately.
 */

/** Where Bus Tracker's service date begins and ends, in hours after midnight. */
export const DAY_START_HOUR = 3;
export const BLOCK_HOURS = 3;
const BLOCKS = 8;
/** A journey with a time at fewer stops than this is a fragment. */
export const MIN_TIMED_STOPS = 5;

export interface ScheduledTrip {
	/** Hours after the service date's midnight the schedule starts it, past 24 after the next midnight. */
	readonly start: number;
	/** How many stops each journey matched to it has a time at, none when no journey was. */
	readonly journeys: readonly number[];
	/** Whether a trip update marks it cancelled. */
	readonly cancelled: boolean;
}

export interface CoverageBlock {
	readonly startHour: number;
	readonly scheduled: number;
	/** Trips a journey with a time at enough stops was matched to. */
	readonly seen: number;
	/** Trips marked cancelled that no such journey ran. */
	readonly cancelled: number;
	/** Journeys matched to a trip another journey had already seen, which add nothing. */
	readonly extras: number;
	/** Journeys with too few timed stops to see the trip they were matched to. */
	readonly fragments: number;
}

export interface DayShare {
	readonly scheduled: number;
	readonly seen: number;
	readonly cancelled: number;
}

/** The service date's blocks, given its scheduled trips. */
export function coverageBlocks(trips: readonly ScheduledTrip[]): CoverageBlock[] {
	checkStarts(trips);
	const blocks: CoverageBlock[] = [];
	for (let index = 0; index < BLOCKS; index += 1) {
		const inBlock = trips.filter((trip) => blockOf(trip.start) === index);
		blocks.push(countBlock(DAY_START_HOUR + index * BLOCK_HOURS, inBlock));
	}
	return blocks;
}

/** The day's scheduled, seen and cancelled trips, whose share is seen over those not cancelled. */
export function dayShare(blocks: readonly CoverageBlock[]): DayShare {
	let scheduled = 0;
	let seen = 0;
	let cancelled = 0;
	for (const block of blocks) {
		scheduled += block.scheduled;
		seen += block.seen;
		cancelled += block.cancelled;
	}
	return { scheduled, seen, cancelled };
}

function countBlock(startHour: number, trips: readonly ScheduledTrip[]): CoverageBlock {
	let seen = 0;
	let cancelled = 0;
	let extras = 0;
	let fragments = 0;
	for (const trip of trips) {
		const full = trip.journeys.filter((stops) => stops >= MIN_TIMED_STOPS).length;
		fragments += trip.journeys.length - full;
		if (full > 0) {
			seen += 1;
			extras += full - 1;
		} else if (trip.cancelled) {
			cancelled += 1;
		}
	}
	return { startHour, scheduled: trips.length, seen, cancelled, extras, fragments };
}

function checkStarts(trips: readonly ScheduledTrip[]): void {
	for (const trip of trips) {
		if (blockOf(trip.start) === null) {
			throw new RangeError(
				`a scheduled trip must start between 3 and 27 hours after midnight, got ${trip.start}`
			);
		}
	}
}

function blockOf(hour: number): number | null {
	const index = Math.floor((hour - DAY_START_HOUR) / BLOCK_HOURS);
	return index >= 0 && index < BLOCKS ? index : null;
}
