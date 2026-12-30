/**
 * The two made-up passes the known-limits figure can show, where Bus
 * Tracker's position is wrong at a stop and the stop's observed time with it.
 * Each pass has the pings Bus Tracker sent and the path the bus really took,
 * so the figure can show how far off the time in the file is.
 */

import { clock, timeStop, type Ping } from './stop-timing.ts';

export const LIMIT_STOP_FEET = 600;
export const LIMIT_SPAN_SECONDS = 300;

export interface LimitExample {
	readonly id: 'jump' | 'frozen';
	readonly label: string;
	/** The label on a phone, where two tabs share one row. */
	readonly shortLabel: string;
	/** Which of the stop's times is wrong. */
	readonly wrong: 'arrival' | 'departure';
	readonly pings: readonly Ping[];
	/** Where the bus really was, as corners of a line. */
	readonly path: readonly Ping[];
}

function points(pairs: number[][]): Ping[] {
	return pairs.map(([seconds, feet]) => ({ seconds, feet }));
}

export const LIMIT_EXAMPLES: readonly LimitExample[] = [
	{
		id: 'jump',
		label: 'A position jump',
		shortLabel: 'Jump',
		wrong: 'arrival',
		pings: points([
			[0, 100],
			[30, 220],
			[60, 600],
			[90, 600],
			[120, 600],
			[150, 600],
			[180, 610],
			[210, 880],
			[240, 1150]
		]),
		path: points([
			[0, 100],
			[150, 600],
			[180, 600],
			[240, 1150],
			[300, 1200]
		])
	},
	{
		id: 'frozen',
		label: 'A frozen position',
		shortLabel: 'Frozen',
		wrong: 'departure',
		pings: points([
			[0, 150],
			[30, 380],
			[60, 600],
			[90, 600],
			[120, 600],
			[150, 600],
			[180, 1080],
			[210, 1130],
			[240, 1160]
		]),
		path: points([
			[0, 150],
			[60, 600],
			[90, 600],
			[150, 1050],
			[300, 1200]
		])
	}
];

/** The stop's time the archive writes, from the pings, and the time the bus really had. */
export function wrongAndTrue(example: LimitExample): { inFile: number; really: number } {
	const result = timeStop(example.pings, LIMIT_STOP_FEET);
	if (result.method !== 'observed') {
		throw new RangeError(`example ${example.id} must be seen at the stop, not ${result.method}`);
	}
	const really = atStop(example.path, LIMIT_STOP_FEET);
	return example.wrong === 'arrival'
		? { inFile: result.arrival, really: really.arrival }
		: { inFile: result.departure, really: really.departure };
}

/** When a path first reaches a stop, and when it last leaves it. */
export function atStop(
	path: readonly Ping[],
	stopFeet: number
): { arrival: number; departure: number } {
	let arrival: number | null = null;
	let departure: number | null = null;
	for (let index = 1; index < path.length; index += 1) {
		const from = path[index - 1];
		const to = path[index];
		if (arrival === null && to.feet >= stopFeet) {
			arrival = crossing(from, to, stopFeet);
		}
		if (from.feet <= stopFeet && to.feet > stopFeet) {
			departure = crossing(from, to, stopFeet);
		}
	}
	if (arrival === null || departure === null) {
		throw new RangeError(`the path never passes the stop at ${stopFeet} feet`);
	}
	return { arrival, departure };
}

function crossing(from: Ping, to: Ping, stopFeet: number): number {
	if (to.feet === from.feet) {
		return from.seconds;
	}
	const share = (stopFeet - from.feet) / (to.feet - from.feet);
	return from.seconds + share * (to.seconds - from.seconds);
}

export interface LimitCell {
	readonly label: string;
	readonly value: string;
}

export function limitReadout(example: LimitExample): LimitCell[] {
	const { inFile, really } = wrongAndTrue(example);
	const early = example.wrong === 'arrival';
	return [
		{ label: 'In the file', value: clock(inFile) },
		{ label: early ? 'Actual arrival' : 'Actual departure', value: clock(really) },
		{ label: 'Off by', value: `${clock(Math.abs(really - inFile))} ${early ? 'early' : 'late'}` }
	];
}

/** What the chart shows, in words, for a screen reader. */
export function describeLimit(example: LimitExample): string {
	const { inFile, really } = wrongAndTrue(example);
	const off = clock(Math.abs(really - inFile));
	if (example.wrong === 'arrival') {
		return (
			`Bus Tracker reports the bus at the stop from ${clock(inFile)}, though it is still on its way, ` +
			`and repeats that position until the bus really gets there at ${clock(really)}. ` +
			`The stop's observed arrival is ${clock(inFile)}, ${off} early.`
		);
	}
	return (
		`The bus leaves the stop at ${clock(really)}, but Bus Tracker repeats the stop position ` +
		`until ${clock(inFile)}, then catches up. The stop's observed departure is ${clock(inFile)}, ${off} late.`
	);
}
