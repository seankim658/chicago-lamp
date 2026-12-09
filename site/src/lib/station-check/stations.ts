/** Finding and describing stations from the platform list. */

import type { Line, Station } from './platform-list.ts';

/**
 * Return the stations whose names hold `query`, ignoring case, spaces and
 * punctuation, so "ohare" finds O'Hare and "clark lake" finds Clark/Lake.
 * Names that start with the query come first. An empty query matches every station.
 */
export function searchStations(stations: readonly Station[], query: string): Station[] {
	const wanted = simplified(query);
	const starts: Station[] = [];
	const contains: Station[] = [];
	for (const station of stations) {
		const name = simplified(station.name);
		if (name.startsWith(wanted)) {
			starts.push(station);
		} else if (name.includes(wanted)) {
			contains.push(station);
		}
	}
	return [...starts, ...contains];
}

/** Return every line that stops at the station, by name. */
export function stationLines(station: Station): Line[] {
	const lines = new Map<string, Line>();
	for (const platform of station.platforms) {
		for (const { line } of platform.lines) {
			lines.set(line.routeId, line);
		}
	}
	return [...lines.values()].sort((a, b) => a.name.localeCompare(b.name));
}

/** Return where a line's trains go, such as "Cottage Grove or Ashland/63rd". */
export function destinationsText(destinations: readonly string[]): string {
	return destinations.join(' or ');
}

function simplified(text: string): string {
	return text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
}
