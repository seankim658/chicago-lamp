/**
 * The home page map, as the build draws it from CTA's schedule.
 *
 * Each path field is SVG path data in the map's own units. `bus` holds one path
 * per band of weekday trips, quietest first. `loop` is the map position of the
 * middle of the Loop.
 */

export interface RouteMap {
	readonly viewBox: string;
	readonly rail: string;
	readonly bus: readonly string[];
	readonly stops: string;
	readonly loop: readonly [number, number];
}

/** How far the view is zoomed in on the whole network, and where across it the Loop sits. */
export interface Framing {
	readonly zoom: number;
	readonly loopAcross: number;
}

export interface Size {
	readonly width: number;
	readonly height: number;
}

const VIEW_BOX = /^-?\d+ -?\d+ \d+ \d+$/;

/** Return the map in `value`, or null when it isn't one, so a bad file shows no map. */
export function parseRouteMap(value: unknown): RouteMap | null {
	if (typeof value !== 'object' || value === null) {
		return null;
	}
	const { viewBox, rail, bus, stops, loop } = value as Record<string, unknown>;
	if (typeof viewBox !== 'string' || !VIEW_BOX.test(viewBox)) {
		return null;
	}
	if (typeof rail !== 'string' || typeof stops !== 'string') {
		return null;
	}
	if (!Array.isArray(bus) || !bus.every((band) => typeof band === 'string')) {
		return null;
	}
	if (!isPoint(loop)) {
		return null;
	}
	return { viewBox, rail, bus, stops, loop };
}

/**
 * Return a view box that fills a box of `size` with the map, zoomed in on it.
 *
 * At zoom 1 the view is as tall as the whole network. The Loop sits halfway
 * down and `loopAcross` of the way across, so the box's shape never moves it.
 */
export function framedViewBox(routeMap: RouteMap, size: Size, framing: Framing): string {
	const networkHeight = Number(routeMap.viewBox.split(' ')[3]);
	const height = networkHeight / framing.zoom;
	const width = height * (size.width / size.height);
	const [loopX, loopY] = routeMap.loop;
	const left = loopX - framing.loopAcross * width;
	const top = loopY - height / 2;
	return [left, top, width, height].map((value) => Math.round(value)).join(' ');
}

function isPoint(value: unknown): value is [number, number] {
	return (
		Array.isArray(value) &&
		value.length === 2 &&
		value.every((coordinate) => Number.isFinite(coordinate))
	);
}
