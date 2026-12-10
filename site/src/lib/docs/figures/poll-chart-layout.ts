/**
 * The two sizes the poll-clock chart is drawn at. A phone gets its own
 * drawing, not the computer one shrunk, so its labels stay readable.
 */

export interface PollChartLayout {
	readonly width: number;
	readonly height: number;
	readonly left: number;
	readonly right: number;
	/** The top of the first call's row. */
	readonly top: number;
	readonly barHeight: number;
	readonly rowStep: number;
	readonly maxSeconds: number;
	/** The font size of the notes drawn on the chart. */
	readonly noteSize: number;
	readonly retryLabel: string;
}

export const POLL_WIDE: PollChartLayout = {
	width: 680,
	height: 160,
	left: 24,
	right: 660,
	top: 34,
	barHeight: 4,
	rowStep: 6,
	maxSeconds: 120,
	noteSize: 12,
	retryLabel: 'Timeout, retried: ok'
};

export const POLL_COMPACT: PollChartLayout = {
	...POLL_WIDE,
	width: 342,
	left: 14,
	right: 330,
	noteSize: 11,
	retryLabel: 'Retried: ok'
};

export function pollX(layout: PollChartLayout, seconds: number): number {
	return layout.left + (seconds / layout.maxSeconds) * (layout.right - layout.left);
}

export function rowY(layout: PollChartLayout, row: number): number {
	return layout.top + row * layout.rowStep;
}
