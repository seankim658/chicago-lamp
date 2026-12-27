/**
 * The home page map, as the build draws it from CTA's schedule.
 *
 * Each path is SVG path data in the map's own units. `bus` holds one path per
 * band of weekday trips, quietest first.
 */

export interface RouteMap {
	readonly frame: Frame;
	readonly rail: readonly RailLine[];
	readonly bus: readonly string[];
	readonly stops: string;
}

/** The box round the whole network, in map units. */
export interface Frame {
	readonly left: number;
	readonly top: number;
	readonly width: number;
	readonly height: number;
}

export interface RailLine {
	readonly routeId: string;
	readonly name: string;
	/** An official colour as `#RRGGBB`, or null when the schedule gives none. */
	readonly color: string | null;
	readonly path: string;
}

export type Point = readonly [number, number];

const VIEW_BOX = /^(-?\d+) (-?\d+) ([1-9]\d*) ([1-9]\d*)$/;
const COLOR = /^#[0-9A-F]{6}$/;
const RAIL_PATH = /^M(-?\d+) (-?\d+)/;

/** Where each line's name starts, in clear space beside its line even at a phone's size. */
const NAME_POINTS: Readonly<Record<string, Point>> = {
	P: [1126, 151],
	Y: [560, 225],
	Red: [1382, 1987],
	Brn: [745, 585],
	Blue: [214, 530],
	G: [454, 1070],
	Pink: [560, 1420],
	Org: [614, 1752]
};

/**
 * How far a line is moved aside, so it doesn't hide the line whose tracks it shares.
 *
 * Red runs beside Brown north of downtown, and Pink beside Green on Lake Street.
 */
const NUDGES: Readonly<Record<string, Point>> = {
	Red: [7, 0],
	Pink: [0, 8]
};

/** Return the map in `value`, or null when it isn't one, so a bad file shows no map. */
export function parseRouteMap(value: unknown): RouteMap | null {
	if (typeof value !== 'object' || value === null) {
		return null;
	}
	const { viewBox, rail, bus, stops } = value as Record<string, unknown>;
	const frame = parseFrame(viewBox);
	if (frame === null || typeof stops !== 'string') {
		return null;
	}
	if (!Array.isArray(rail) || !rail.every(isRailLine)) {
		return null;
	}
	if (!Array.isArray(bus) || !bus.every((band) => typeof band === 'string')) {
		return null;
	}
	return { frame, rail, bus, stops };
}

/**
 * Return where a line's name goes, in map units.
 *
 * A line this site has no place for, such as one CTA adds, is named where its
 * path starts, so no line is ever left without a name.
 */
export function namePoint(line: RailLine): Point {
	const placed = NAME_POINTS[line.routeId];
	if (placed) {
		return placed;
	}
	const [, x, y] = RAIL_PATH.exec(line.path) ?? [];
	return [Number(x), Number(y)];
}

/** Return how far to move a line aside, in map units. */
export function nudge(line: RailLine): Point {
	return NUDGES[line.routeId] ?? [0, 0];
}

function parseFrame(viewBox: unknown): Frame | null {
	const match = typeof viewBox === 'string' ? VIEW_BOX.exec(viewBox) : null;
	if (match === null) {
		return null;
	}
	const [left, top, width, height] = match.slice(1).map(Number);
	return { left, top, width, height };
}

function isRailLine(value: unknown): value is RailLine {
	if (typeof value !== 'object' || value === null) {
		return false;
	}
	const { routeId, name, color, path } = value as Record<string, unknown>;
	return (
		typeof routeId === 'string' &&
		typeof name === 'string' &&
		(color === null || (typeof color === 'string' && COLOR.test(color))) &&
		typeof path === 'string' &&
		RAIL_PATH.test(path)
	);
}
