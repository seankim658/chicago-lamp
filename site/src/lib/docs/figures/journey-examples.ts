/**
 * The four made-up trips the journey figure can show, one for each way a trip
 * is or isn't split, with what the figure says about each.
 */

import { clock } from './stop-timing.ts';
import {
	fallAt,
	OUT_OF_SERVICE_SECONDS,
	splitJourneys,
	type Ping,
	type PlacedPing,
	type Reason
} from './journeys.ts';

/** A stretch of time the chart draws. A trip with a long wait is drawn in two, with a break between. */
export type Span = readonly [number, number];

export interface JourneyExample {
	readonly id: 'restart' | 'glitch' | 'wait' | 'turn';
	readonly label: string;
	/** The label on a phone, where four tabs share one row. */
	readonly shortLabel: string;
	readonly spans: readonly Span[];
	readonly placed: readonly PlacedPing[];
}

const NORTH = { route: '1', pattern: 'north', direction: 'Northbound' } as const;
const SOUTH = { route: '1', pattern: 'south', direction: 'Southbound' } as const;
const WHOLE: readonly Span[] = [[0, 480]];

/** Pings 30 seconds apart from the given time, at the given distances. */
function every30(start: number, feet: number[], pattern: Omit<Ping, 'seconds' | 'feet'> = NORTH) {
	return feet.map((distance, index) => ({
		seconds: start + index * 30,
		feet: distance,
		...pattern
	}));
}

function example(
	id: JourneyExample['id'],
	labels: [string, string],
	spans: readonly Span[],
	pings: Ping[]
): JourneyExample {
	return { id, label: labels[0], shortLabel: labels[1], spans, placed: splitJourneys(pings) };
}

export const JOURNEY_EXAMPLES: readonly JourneyExample[] = [
	example('restart', ['Starts again', 'Restarts'], WHOLE, [
		...every30(0, [8200, 8800, 9500, 10100, 10800, 11300, 11800, 11800, 11800, 11800, 11800]),
		...every30(330, [200, 800, 1500, 2100, 2800, 3400])
	]),
	example('glitch', ['GPS error', 'GPS error'], WHOLE, [
		...every30(0, [2000, 2600, 3300, 3900, 4600, 5200, 5900, 2900, 6500]),
		...every30(270, [7100, 7800, 8400, 9000, 9700, 10300, 10900, 11400])
	]),
	example(
		'wait',
		['Long wait', 'Long wait'],
		[
			[0, 240],
			[2580, 2820]
		],
		[
			...every30(0, [3000, 3600, 4300, 4900, 5500, 6100, 6600, 7200, 7800]),
			...every30(2580, [7900, 8400, 8900, 9300, 9800, 10300, 10700, 11100, 11500])
		]
	),
	example('turn', ['Turns around', 'Turns'], WHOLE, [
		...every30(0, [8200, 8800, 9500, 10100, 10800, 11300, 11800, 11800]),
		...every30(240, [100, 700, 1300, 1900, 2500, 3100, 3700, 4300, 4900], SOUTH)
	])
];

/** The index of the first ping of the trip's second journey, or null when the trip is one journey. */
export function secondJourneyStart(example: JourneyExample): number | null {
	const index = example.placed.findIndex((item) => item.journey === 1);
	return index === -1 ? null : index;
}

export interface ReadoutCell {
	readonly label: string;
	/** Null where the trip has no second journey. */
	readonly value: string | null;
	/** Whether the value is a short figure, set large, rather than a sentence. */
	readonly figure: boolean;
}

export function readout(example: JourneyExample): ReadoutCell[] {
	const start = secondJourneyStart(example);
	const journeys = new Set(example.placed.map((item) => item.journey)).size;
	return [
		{ label: 'Journeys', value: String(journeys), figure: true },
		{
			label: 'New journey at',
			value: start === null ? null : clock(example.placed[start].ping.seconds),
			figure: true
		},
		{ label: 'Why', value: why(example, start), figure: false }
	];
}

function why(example: JourneyExample, start: number | null): string {
	if (start !== null) {
		return reasonText(example, start, example.placed[start].reasons[0]);
	}
	if (example.placed.some((item) => item.glitch)) {
		return 'A fall undone within 2 minutes';
	}
	return 'Nothing starts a new journey';
}

function reasonText(example: JourneyExample, index: number, reason: Reason): string {
	const pings = example.placed.map((item) => item.ping);
	switch (reason) {
		case 'restart':
			return `Fell ${feet(fallAt(pings, index))} ft, more than 2,500`;
		case 'wait':
			return `${waitMinutes(pings, index)} minutes without a ping, more than ${OUT_OF_SERVICE_SECONDS / 60}`;
		case 'turn':
			return 'Moved onto a pattern going the other way';
		case 'unknown direction':
			return 'Moved onto or off a pattern with no direction';
		case 'route':
			return 'Changed route';
	}
}

export function waitMinutes(pings: readonly Ping[], index: number): number {
	return Math.round((pings[index].seconds - pings[index - 1].seconds) / 60);
}

export function feet(distance: number | null): string {
	if (distance === null) {
		throw new RangeError('a fall needs an earlier ping on the same pattern to measure from');
	}
	return distance.toLocaleString('en-US');
}

/** What the chart shows, in words, for a screen reader. */
export function describe(example: JourneyExample): string {
	const start = secondJourneyStart(example);
	if (start === null) {
		return describeOneJourney(example);
	}
	const at = clock(example.placed[start].ping.seconds);
	return `One trip ID. ${why(example, start)}, so a new journey begins at ${at}.`;
}

function describeOneJourney(example: JourneyExample): string {
	const glitch = example.placed.find((item) => item.glitch);
	if (glitch === undefined) {
		return 'One trip ID, and nothing in its pings starts a new journey.';
	}
	return (
		`One trip ID. At ${clock(glitch.ping.seconds)} a ping falls back, but the next ping is past ` +
		'where the fall began, so it was a GPS error and the trip stays one journey. ' +
		'The stray ping is left out at step 3.'
	);
}
