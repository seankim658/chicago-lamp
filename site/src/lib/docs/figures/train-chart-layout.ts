/**
 * The two sizes the train-arrival chart is drawn at. A phone gets its own
 * drawing, not the computer one shrunk, so its labels stay readable.
 */

export interface TrainChartLayout {
	readonly width: number;
	readonly height: number;
	readonly left: number;
	readonly right: number;
	/** The height of each station's row, from the top. */
	readonly rows: Readonly<Record<string, number>>;
	readonly bottom: number;
	readonly maxSeconds: number;
	readonly secondTicks: readonly number[];
	readonly stationLabel: (station: string) => string;
	readonly reportRadius: number;
	/** The font size of the notes drawn on the chart. */
	readonly noteSize: number;
	readonly gapLabel: (gap: string) => string;
	/** The note beside the cut where a run goes back to a station, in a bold line and a plain one. */
	readonly splitNote: (station: string) => readonly [string, string];
	/** Whether that note sits at the top of the cut, clear of the notes near the axis. */
	readonly splitNoteAtTop: boolean;
}

export const TRAIN_WIDE: TrainChartLayout = {
	width: 680,
	height: 290,
	left: 84,
	right: 656,
	rows: { D: 50, C: 120, B: 190 },
	bottom: 244,
	maxSeconds: 180,
	secondTicks: [0, 30, 60, 90, 120, 150, 180],
	stationLabel: (station) => `Station ${station}`,
	reportRadius: 5,
	noteSize: 12,
	gapLabel: (gap) => `${gap} between reports, more than 2 minutes`,
	splitNote: (station) => ['New trip', `the run goes back to ${station}`],
	splitNoteAtTop: false
};

export const TRAIN_COMPACT: TrainChartLayout = {
	width: 342,
	height: 262,
	left: 34,
	right: 330,
	rows: { D: 52, C: 110, B: 168 },
	bottom: 214,
	maxSeconds: 180,
	secondTicks: [0, 60, 120, 180],
	stationLabel: (station) => station,
	reportRadius: 4.5,
	noteSize: 11,
	gapLabel: (gap) => `${gap} apart, over 2 minutes`,
	splitNote: (station) => ['New trip', `back to ${station}`],
	splitNoteAtTop: true
};

export function trainX(layout: TrainChartLayout, seconds: number): number {
	return layout.left + (seconds / layout.maxSeconds) * (layout.right - layout.left);
}

export function trainY(layout: TrainChartLayout, station: string): number {
	const y = layout.rows[station];
	if (y === undefined) {
		throw new RangeError(`the chart has no row for station ${station}`);
	}
	return y;
}
