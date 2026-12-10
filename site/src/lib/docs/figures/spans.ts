/**
 * A time axis drawn as one or more stretches of time, with a break between
 * stretches, so a figure can show what happens either side of a long wait
 * without the wait taking up the chart.
 */

/** A stretch of time the chart draws, from and to, in seconds. */
export type Span = readonly [number, number];

/** Where a time axis sits across a chart, and the room it leaves at each break. */
export interface SpanAxis {
	readonly left: number;
	readonly right: number;
	readonly breakGap: number;
}

/** The x of a time. Each stretch gets a share of the width in proportion to its length. */
export function spanX(axis: SpanAxis, spans: readonly Span[], seconds: number): number {
	const plotted = axis.right - axis.left - (spans.length - 1) * axis.breakGap;
	const total = spans.reduce((sum, [from, to]) => sum + to - from, 0);
	let x = axis.left;
	for (const [from, to] of spans) {
		const width = ((to - from) / total) * plotted;
		if (seconds >= from && seconds <= to) {
			return x + ((seconds - from) / (to - from)) * width;
		}
		x += width + axis.breakGap;
	}
	throw new RangeError(`${seconds} s is outside every stretch of time the chart draws`);
}

/** The times labelled on the axis, one every step from the start of each stretch. */
export function spanTicks(spans: readonly Span[], stepSeconds: number): number[] {
	const ticks: number[] = [];
	for (const [from, to] of spans) {
		for (let seconds = from; seconds <= to; seconds += stepSeconds) {
			ticks.push(seconds);
		}
	}
	return ticks;
}
