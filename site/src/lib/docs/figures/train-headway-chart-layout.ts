/**
 * The two sizes the train headway chart is drawn at. A phone gets its own
 * drawing, not the computer one shrunk, so its labels stay readable.
 */

import type { SpanAxis } from './spans.ts';

export interface TrainHeadwayChartLayout extends SpanAxis {
	readonly width: number;
	readonly height: number;
	/** The y of each station's row, from the top. */
	readonly rows: Readonly<Record<string, number>>;
	readonly bottom: number;
	/** Seconds between time labels within one stretch of time. */
	readonly tickSeconds: number;
	readonly stationLabel: (station: string) => string;
	/** How far below the time axis the headway brackets sit. */
	readonly bracketDrop: number;
	readonly dotRadius: number;
	/** The font size of the notes drawn on the chart. */
	readonly noteSize: number;
	/** The note above an untimed arrival's window. */
	readonly untimedNote: (run: string) => string;
}

export const TRAIN_HEADWAY_WIDE: TrainHeadwayChartLayout = {
	width: 680,
	height: 312,
	left: 84,
	right: 656,
	breakGap: 56,
	rows: { D: 56, C: 128, B: 200 },
	bottom: 232,
	tickSeconds: 300,
	stationLabel: (station) => `Station ${station}`,
	bracketDrop: 38,
	dotRadius: 5,
	noteSize: 12,
	untimedNote: (run) => `${run} arrived sometime in the box`
};

export const TRAIN_HEADWAY_COMPACT: TrainHeadwayChartLayout = {
	width: 342,
	height: 292,
	left: 34,
	right: 326,
	breakGap: 40,
	rows: { D: 64, C: 122, B: 180 },
	bottom: 212,
	tickSeconds: 600,
	stationLabel: (station) => station,
	bracketDrop: 38,
	dotRadius: 4.5,
	noteSize: 11,
	untimedNote: (run) => `${run} arrived in the box`
};

/** The y of a station's row. */
export function rowY(layout: TrainHeadwayChartLayout, station: string): number {
	const y = layout.rows[station];
	if (y === undefined) {
		throw new RangeError(`the chart has no row for station ${station}`);
	}
	return y;
}
