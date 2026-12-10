/**
 * The three made-up journeys the stop-timing figure can show, one for each
 * way a stop's time is found, with what the figure says about each.
 */

import { clock, NEAR_FEET, timeStop, type Ping, type StopTime } from './stop-timing.ts';

export const STOP_FEET = 600;

export interface Example {
	readonly id: 'seen' | 'between' | 'unknown';
	readonly label: string;
	/** The label on a phone, where three tabs share one row. */
	readonly shortLabel: string;
	readonly pings: readonly Ping[];
	readonly result: StopTime;
}

function example(id: Example['id'], label: string, shortLabel: string, pairs: number[][]): Example {
	const pings = pairs.map(([seconds, feet]) => ({ seconds, feet }));
	return { id, label, shortLabel, pings, result: timeStop(pings, STOP_FEET) };
}

export const EXAMPLES: readonly Example[] = [
	example('seen', 'Seen at the stop', 'At the stop', [
		[0, 120],
		[30, 380],
		[60, 540],
		[90, 560],
		[120, 650],
		[150, 900],
		[180, 1150]
	]),
	example('between', 'Worked out between pings', 'Worked out', [
		[0, 150],
		[30, 420],
		[60, 760],
		[90, 1050]
	]),
	example('unknown', 'No time', 'No time', [
		[0, 150],
		[30, 420],
		[180, 1100]
	])
];

export interface ReadoutCell {
	readonly label: string;
	/** Null where the archive writes null. */
	readonly value: string | null;
	/** Whether the value is a code word, such as a method name. */
	readonly code: boolean;
}

export function readout(result: StopTime): ReadoutCell[] {
	const times = timesOf(result);
	return [
		{ label: 'Arrival', value: times.arrival, code: false },
		{ label: 'Departure', value: times.departure, code: false },
		{ label: 'Dwell', value: times.dwell, code: false },
		{ label: 'Method', value: result.method, code: true }
	];
}

function timesOf(result: StopTime): Record<'arrival' | 'departure' | 'dwell', string | null> {
	if (result.method === 'observed') {
		return {
			arrival: clock(result.arrival),
			departure: clock(result.departure),
			dwell: clock(result.departure - result.arrival)
		};
	}
	if (result.method === 'interpolated') {
		return { arrival: clock(result.time), departure: clock(result.time), dwell: null };
	}
	return { arrival: null, departure: null, dwell: null };
}

/** What the chart shows, in words, for a screen reader. */
export function describe(item: Example): string {
	const { pings, result } = item;
	const at = (index: number): string => clock(pings[index].seconds);
	if (result.method === 'observed') {
		return (
			`${pings.length} pings. ${result.used.length} fall within ${NEAR_FEET} feet of the stop, ` +
			`so arrival is ${clock(result.arrival)} and departure ${clock(result.departure)}.`
		);
	}
	if (result.method === 'interpolated') {
		const [from, to] = result.used;
		return (
			`No two pings fall within ${NEAR_FEET} feet of the stop. The bus passed it between the pings ` +
			`at ${at(from)} and ${at(to)}, so its time is worked out in proportion to distance, ` +
			`at ${clock(result.time)}.`
		);
	}
	return describeNoTime(item);
}

function describeNoTime({ pings, result }: Example): string {
	if (result.method !== null || result.between === null) {
		return 'No ping comes before the stop, so it has no time.';
	}
	const [from, to] = result.between;
	const either = `The pings either side of the stop, at ${clock(pings[from].seconds)} and ${clock(pings[to].seconds)},`;
	if (result.reason === 'speed') {
		return `${either} are too far apart for a bus to cover at 60 miles an hour, so the stop has no time.`;
	}
	const gap = clock(pings[to].seconds - pings[from].seconds);
	return `${either} are ${gap} apart, more than 2 minutes, so the stop has no time.`;
}
