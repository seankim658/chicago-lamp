/**
 * The two sizes the journey chart is drawn at. A phone gets its own drawing,
 * not the computer one shrunk, so its labels stay readable.
 */

import type { Span } from './journey-examples.ts';

export interface JourneyChartLayout {
	readonly width: number;
	readonly height: number;
	readonly left: number;
	readonly right: number;
	readonly top: number;
	readonly bottom: number;
	readonly maxFeet: number;
	readonly feetTicks: readonly number[];
	/** Whether the top distance label carries the unit. */
	readonly unitOnTop: boolean;
	/** Seconds between time labels within one stretch of time. */
	readonly tickSeconds: number;
	/** The room left between two stretches of time, where the axis breaks. */
	readonly breakGap: number;
	readonly pingRadius: number;
	/** The font size of the notes drawn on the chart. */
	readonly noteSize: number;
	/** Whether "New journey" sits above the chart, over the line it names. */
	readonly labelAbove: boolean;
	readonly restartNote: readonly string[];
	readonly glitchNote: readonly string[];
	/** How far the GPS error note sits above its ping, so it clears the axis. */
	readonly glitchNoteRaise: number;
	readonly waitNote: (minutes: number) => readonly string[];
	readonly turnNote: string;
}

export const JOURNEY_WIDE: JourneyChartLayout = {
	width: 680,
	height: 320,
	left: 66,
	right: 656,
	top: 24,
	bottom: 284,
	maxFeet: 12000,
	feetTicks: [0, 3000, 6000, 9000, 12000],
	unitOnTop: true,
	tickSeconds: 60,
	breakGap: 64,
	pingRadius: 4.5,
	noteSize: 12,
	labelAbove: false,
	restartNote: ['More than 2,500, and the', "next ping doesn't undo it"],
	glitchNote: [
		'Back past the fall 30 s later,',
		'so no new journey. Left',
		"out at step 3, as it's behind."
	],
	glitchNoteRaise: 0,
	waitNote: (minutes) => [`${minutes} minutes without a ping, more than 30`],
	turnNote: 'Its feet count from its own start'
};

export const JOURNEY_COMPACT: JourneyChartLayout = {
	width: 342,
	height: 270,
	left: 48,
	right: 322,
	top: 40,
	bottom: 226,
	maxFeet: 12000,
	feetTicks: [0, 6000, 12000],
	unitOnTop: false,
	tickSeconds: 120,
	breakGap: 44,
	pingRadius: 3.5,
	noteSize: 11,
	labelAbove: true,
	restartNote: ['More than 2,500,', 'and not undone'],
	glitchNote: ['Undone 30 s later,', 'so no new journey.', 'Left out at step 3.'],
	glitchNoteRaise: 26,
	waitNote: (minutes) => [`${minutes} min without a ping,`, 'more than 30'],
	turnNote: 'Its own start is 0'
};

/**
 * The x of a time. Each stretch of time gets a share of the width in
 * proportion to its length, with a break between stretches.
 */
export function journeyX(
	layout: JourneyChartLayout,
	spans: readonly Span[],
	seconds: number
): number {
	const plotted = layout.right - layout.left - (spans.length - 1) * layout.breakGap;
	const total = spans.reduce((sum, [from, to]) => sum + to - from, 0);
	let x = layout.left;
	for (const [from, to] of spans) {
		const width = ((to - from) / total) * plotted;
		if (seconds >= from && seconds <= to) {
			return x + ((seconds - from) / (to - from)) * width;
		}
		x += width + layout.breakGap;
	}
	throw new RangeError(`${seconds} s is outside every stretch of time the chart draws`);
}

export function journeyY(layout: JourneyChartLayout, feet: number): number {
	return layout.bottom - (feet / layout.maxFeet) * (layout.bottom - layout.top);
}

/** The times labelled on the time axis, every tick within each stretch. */
export function timeTicks(layout: JourneyChartLayout, spans: readonly Span[]): number[] {
	const ticks: number[] = [];
	for (const [from, to] of spans) {
		for (let seconds = from; seconds <= to; seconds += layout.tickSeconds) {
			ticks.push(seconds);
		}
	}
	return ticks;
}

/** A tick label on the distance axis. */
export function journeyFeetLabel(layout: JourneyChartLayout, feet: number): string {
	const text = feet.toLocaleString('en-US');
	return layout.unitOnTop && feet === layout.maxFeet ? `${text} ft` : text;
}
