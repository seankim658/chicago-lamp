/**
 * The home page map, as the build draws it from CTA's schedule.
 *
 * Each field is SVG path data in the map's own units. `bus` holds one path per
 * band of weekday trips, quietest first.
 */

export interface RouteMap {
	readonly viewBox: string;
	readonly rail: string;
	readonly bus: readonly string[];
	readonly stops: string;
}

const VIEW_BOX = /^-?\d+ -?\d+ \d+ \d+$/;

/** Return the map in `value`, or null when it isn't one, so a bad file shows no map. */
export function parseRouteMap(value: unknown): RouteMap | null {
	if (typeof value !== 'object' || value === null) {
		return null;
	}
	const { viewBox, rail, bus, stops } = value as Record<string, unknown>;
	if (typeof viewBox !== 'string' || !VIEW_BOX.test(viewBox)) {
		return null;
	}
	if (typeof rail !== 'string' || typeof stops !== 'string') {
		return null;
	}
	if (!Array.isArray(bus) || !bus.every((band) => typeof band === 'string')) {
		return null;
	}
	return { viewBox, rail, bus, stops };
}
