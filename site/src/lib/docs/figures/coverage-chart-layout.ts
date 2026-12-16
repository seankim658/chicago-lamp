/**
 * The two sizes the coverage chart is drawn at. A phone gets its own drawing,
 * not the computer one shrunk, so its labels stay readable.
 */

export interface CoverageChartLayout {
	readonly width: number;
	readonly height: number;
	readonly left: number;
	readonly right: number;
	/** The y the squares stack up from. */
	readonly base: number;
	/** How far down the failing block's shading starts, below its note. */
	readonly shadeTop: number;
	readonly square: number;
	readonly gap: number;
	readonly noteSize: number;
	/** The labels at the block edges, from 3 a.m. to 3 a.m. the next day. */
	readonly edgeLabels: readonly string[];
	readonly countLabel: (seen: number, scheduled: number) => string;
	readonly failingNote: readonly string[];
	/** Each note is a bold first line, then any plain lines. */
	readonly extraNote: readonly string[];
	readonly fragmentNote: readonly string[];
	/** The cancelled trip's note, which sits beside its square. */
	readonly cancelledNote: readonly string[];
	/** Whether the extra journey's note sits beside it, rather than above. */
	readonly extraNoteBeside: boolean;
}

export const COVERAGE_WIDE: CoverageChartLayout = {
	width: 680,
	height: 244,
	left: 8,
	right: 672,
	base: 196,
	shadeTop: 18,
	square: 14,
	gap: 4,
	noteSize: 12,
	edgeLabels: ['3 a.m.', '6', '9', 'Noon', '3 p.m.', '6', '9', 'Midnight', '3 a.m.'],
	countLabel: (seen, scheduled) => `${seen} of ${scheduled}`,
	failingNote: ['Collection failing'],
	extraNote: ['Split journey', 'same trip, counted once'],
	fragmentNote: ['Fragment, 3 stops,', 'not counted'],
	cancelledNote: ['Cancelled by CTA', 'left out of the share'],
	extraNoteBeside: true
};

export const COVERAGE_COMPACT: CoverageChartLayout = {
	width: 342,
	height: 222,
	left: 4,
	right: 338,
	base: 172,
	shadeTop: 30,
	square: 10,
	gap: 3,
	noteSize: 11,
	edgeLabels: ['3a', '6a', '9a', '12p', '3p', '6p', '9p', '12a', '3a'],
	countLabel: (seen, scheduled) => `${seen}/${scheduled}`,
	failingNote: ['Collection', 'failing'],
	extraNote: ['Extra'],
	fragmentNote: ['Fragment'],
	cancelledNote: ['Cancelled'],
	extraNoteBeside: false
};

export function columnWidth(layout: CoverageChartLayout): number {
	return (layout.right - layout.left) / 8;
}

/** The x of the middle of a block's column, counted from 0. */
export function columnMiddle(layout: CoverageChartLayout, index: number): number {
	return layout.left + (index + 0.5) * columnWidth(layout);
}

/** The y of the top of the nth square up a stack, counted from 0. */
export function squareTop(layout: CoverageChartLayout, position: number): number {
	return layout.base - (position + 1) * (layout.square + layout.gap) + layout.gap;
}
