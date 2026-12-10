/**
 * The two sizes the known-limits chart is drawn at. A phone gets its own
 * drawing, not the computer one shrunk, so its labels stay readable.
 */

import { LIMIT_SPAN_SECONDS } from './limit-examples.ts';

export interface LimitChartLayout {
	readonly width: number;
	readonly height: number;
	readonly left: number;
	readonly right: number;
	readonly top: number;
	readonly bottom: number;
	readonly maxFeet: number;
	readonly secondTicks: readonly number[];
	readonly feetTicks: readonly number[];
	readonly feetTitle: string;
	/** Whether the top distance label carries the unit. */
	readonly unitOnTop: boolean;
	readonly stopLabel: string;
	readonly pingRadius: number;
	/** The font size of the notes drawn on the chart. */
	readonly noteSize: number;
	/** Whether the line labels sit above the chart, both to the right of their lines. */
	readonly labelsAbove: boolean;
	readonly fileLabel: (wrong: 'arrival' | 'departure') => string;
	readonly jumpNote: string;
	readonly frozenNote: string;
}

export const LIMIT_WIDE: LimitChartLayout = {
	width: 680,
	height: 320,
	left: 56,
	right: 656,
	top: 24,
	bottom: 284,
	maxFeet: 1200,
	secondTicks: [0, 60, 120, 180, 240, 300],
	feetTicks: [0, 300, 600, 900, 1200],
	feetTitle: 'Distance along the route',
	unitOnTop: true,
	stopLabel: 'Stop, and 100 ft either side',
	pingRadius: 5,
	noteSize: 12,
	labelsAbove: false,
	fileLabel: (wrong) => (wrong === 'arrival' ? 'Arrival in the file' : 'Departure in the file'),
	jumpNote: 'Bus Tracker jumps ahead',
	frozenNote: 'Bus Tracker repeats the stop'
};

export const LIMIT_COMPACT: LimitChartLayout = {
	width: 342,
	height: 270,
	left: 40,
	right: 330,
	top: 40,
	bottom: 226,
	maxFeet: 1200,
	secondTicks: [0, 120, 240],
	feetTicks: [0, 600, 1200],
	feetTitle: 'Feet along the route',
	unitOnTop: false,
	stopLabel: 'Stop',
	pingRadius: 4.5,
	noteSize: 11,
	labelsAbove: true,
	fileLabel: () => 'In the file',
	jumpNote: 'Jumps ahead',
	frozenNote: 'Repeats the stop'
};

export function limitX(layout: LimitChartLayout, seconds: number): number {
	return layout.left + (seconds / LIMIT_SPAN_SECONDS) * (layout.right - layout.left);
}

export function limitY(layout: LimitChartLayout, feet: number): number {
	return layout.bottom - (feet / layout.maxFeet) * (layout.bottom - layout.top);
}
