/**
 * The two sizes the headway chart is drawn at. A phone gets its own drawing,
 * not the computer one shrunk, so its labels stay readable.
 */

import { HEADWAY_SPAN_SECONDS } from './headway-examples.ts';

export interface HeadwayChartLayout {
	readonly width: number;
	readonly height: number;
	readonly left: number;
	readonly right: number;
	readonly top: number;
	readonly bottom: number;
	readonly maxFeet: number;
	/** Whether the top distance label carries the unit. */
	readonly unitOnTop: boolean;
	/** Seconds between time labels. */
	readonly tickSeconds: number;
	/** How far below the time axis the headway brackets sit. */
	readonly bracketDrop: number;
	readonly dotRadius: number;
	/** The font size of the notes drawn on the chart. */
	readonly noteSize: number;
	readonly otherDateNote: readonly [string, string];
	/** The note beside an untimed bus's window, in two lines. */
	readonly untimedNote: (bus: string) => readonly [string, string];
	/** Which side of the untimed bus's window its note sits, to keep clear of the buses either side. */
	readonly untimedNoteSide: 'left' | 'right';
}

export const HEADWAY_WIDE: HeadwayChartLayout = {
	width: 680,
	height: 330,
	left: 66,
	right: 656,
	top: 24,
	bottom: 250,
	maxFeet: 12000,
	unitOnTop: true,
	tickSeconds: 300,
	bracketDrop: 38,
	dotRadius: 5,
	noteSize: 12,
	otherDateNote: ['On another', 'service date'],
	untimedNote: (bus) => [`${bus} passed`, 'sometime here'],
	untimedNoteSide: 'left'
};

export const HEADWAY_COMPACT: HeadwayChartLayout = {
	width: 342,
	height: 290,
	left: 46,
	right: 326,
	top: 36,
	bottom: 210,
	maxFeet: 12000,
	unitOnTop: false,
	tickSeconds: 600,
	bracketDrop: 38,
	dotRadius: 4.5,
	noteSize: 11,
	otherDateNote: ['Another', "date's trip"],
	untimedNote: (bus) => [`${bus} passed`, 'in here'],
	untimedNoteSide: 'right'
};

export function headwayX(layout: HeadwayChartLayout, start: number, seconds: number): number {
	return layout.left + ((seconds - start) / HEADWAY_SPAN_SECONDS) * (layout.right - layout.left);
}

export function headwayY(layout: HeadwayChartLayout, feet: number): number {
	return layout.bottom - (feet / layout.maxFeet) * (layout.bottom - layout.top);
}

/** The times labelled on the time axis. */
export function headwayTicks(layout: HeadwayChartLayout, start: number): number[] {
	const ticks: number[] = [];
	for (
		let seconds = start;
		seconds <= start + HEADWAY_SPAN_SECONDS;
		seconds += layout.tickSeconds
	) {
		ticks.push(seconds);
	}
	return ticks;
}
