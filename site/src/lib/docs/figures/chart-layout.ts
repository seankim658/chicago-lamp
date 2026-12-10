/**
 * The two sizes the stop-timing chart is drawn at. A phone gets its own
 * drawing, not the computer one shrunk, so its labels stay readable.
 */

export interface ChartLayout {
	readonly width: number;
	readonly height: number;
	readonly left: number;
	readonly right: number;
	readonly top: number;
	readonly bottom: number;
	readonly maxSeconds: number;
	readonly maxFeet: number;
	readonly secondTicks: readonly number[];
	readonly feetTicks: readonly number[];
	readonly feetTitle: string;
	/** Whether the top distance label carries the unit, where the axis title doesn't. */
	readonly unitOnTop: boolean;
	readonly pingRadius: number;
	/** The font size of the notes drawn on the chart. */
	readonly noteSize: number;
	/** Whether arrival and departure labels sit outside the lines they name. */
	readonly labelsOutside: boolean;
	readonly gapLabel: (gap: string) => string;
}

export const WIDE: ChartLayout = {
	width: 680,
	height: 320,
	left: 56,
	right: 656,
	top: 24,
	bottom: 284,
	maxSeconds: 180,
	maxFeet: 1200,
	secondTicks: [0, 30, 60, 90, 120, 150, 180],
	feetTicks: [0, 300, 600, 900, 1200],
	feetTitle: 'Distance along the route',
	unitOnTop: true,
	pingRadius: 5,
	noteSize: 12,
	labelsOutside: false,
	gapLabel: (gap) => `${gap} between pings, more than 2 minutes`
};

export const COMPACT: ChartLayout = {
	width: 342,
	height: 260,
	left: 40,
	right: 330,
	top: 38,
	bottom: 220,
	maxSeconds: 180,
	maxFeet: 1200,
	secondTicks: [0, 60, 120, 180],
	feetTicks: [0, 600, 1200],
	feetTitle: 'Feet along the route',
	unitOnTop: false,
	pingRadius: 4.5,
	noteSize: 11,
	labelsOutside: true,
	gapLabel: (gap) => `${gap} apart, over 2 minutes`
};

export function xOf(layout: ChartLayout, seconds: number): number {
	return layout.left + (seconds / layout.maxSeconds) * (layout.right - layout.left);
}

export function yOf(layout: ChartLayout, feet: number): number {
	return layout.bottom - (feet / layout.maxFeet) * (layout.bottom - layout.top);
}

/** A tick label on the distance axis. */
export function feetLabel(layout: ChartLayout, feet: number): string {
	const text = feet.toLocaleString('en-US');
	return layout.unitOnTop && feet === layout.maxFeet ? `${text} ft` : text;
}
