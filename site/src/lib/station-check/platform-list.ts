/**
 * The 'L' stations and platforms the recording page offers, as the build lists them from CTA's schedule.
 *
 * Each platform names the lines that stop there, busiest first, with where
 * their trains go. A platform's label is the bracketed part of its name, such
 * as Elevated, or null when its name has none.
 */

export interface Line {
	readonly routeId: string;
	readonly name: string;
	/** An official colour as `#RRGGBB`, or null when the schedule gives none. */
	readonly color: string | null;
}

export interface LineAtPlatform {
	readonly line: Line;
	readonly destinations: readonly string[];
}

export interface Platform {
	readonly stopId: string;
	readonly label: string | null;
	readonly lines: readonly LineAtPlatform[];
}

export interface Station {
	readonly stationId: string;
	readonly name: string;
	readonly platforms: readonly Platform[];
}

export interface PlatformList {
	readonly stations: readonly Station[];
}

type Fields = Record<string, unknown>;

const COLOR = /^#[0-9A-F]{6}$/;

/** Return the list in `value`, or null when it isn't one, so a bad file offers no stations. */
export function parsePlatformList(value: unknown): PlatformList | null {
	if (!isFields(value) || !isFields(value.lines) || !Array.isArray(value.stations)) {
		return null;
	}
	const lines = parseLines(value.lines);
	if (lines === null) {
		return null;
	}
	const stations = value.stations.map((station) => parseStation(station, lines));
	return allParsed(stations) ? { stations } : null;
}

function parseLines(fields: Fields): Map<string, Line> | null {
	const lines = new Map<string, Line>();
	for (const [routeId, value] of Object.entries(fields)) {
		if (!isFields(value) || !isText(value.name)) {
			return null;
		}
		const color = value.color;
		if (color !== null && !(typeof color === 'string' && COLOR.test(color))) {
			return null;
		}
		lines.set(routeId, { routeId, name: value.name, color });
	}
	return lines;
}

function parseStation(value: unknown, lines: Map<string, Line>): Station | null {
	if (!isFields(value) || !isText(value.stationId) || !isText(value.name)) {
		return null;
	}
	if (!Array.isArray(value.platforms) || value.platforms.length === 0) {
		return null;
	}
	const platforms = value.platforms.map((platform) => parsePlatform(platform, lines));
	if (!allParsed(platforms)) {
		return null;
	}
	return { stationId: value.stationId, name: value.name, platforms };
}

function parsePlatform(value: unknown, lines: Map<string, Line>): Platform | null {
	if (!isFields(value) || !isText(value.stopId)) {
		return null;
	}
	if (!(value.label === null || isText(value.label))) {
		return null;
	}
	if (!Array.isArray(value.lines) || value.lines.length === 0) {
		return null;
	}
	const atPlatform = value.lines.map((line) => parseLineAtPlatform(line, lines));
	if (!allParsed(atPlatform)) {
		return null;
	}
	return { stopId: value.stopId, label: value.label, lines: atPlatform };
}

function parseLineAtPlatform(value: unknown, lines: Map<string, Line>): LineAtPlatform | null {
	if (!isFields(value) || typeof value.routeId !== 'string') {
		return null;
	}
	const line = lines.get(value.routeId);
	const destinations = value.destinations;
	if (line === undefined || !Array.isArray(destinations) || !destinations.every(isText)) {
		return null;
	}
	return { line, destinations };
}

function allParsed<T>(values: (T | null)[]): values is T[] {
	return values.every((value) => value !== null);
}

function isFields(value: unknown): value is Fields {
	return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isText(value: unknown): value is string {
	return typeof value === 'string' && value !== '';
}

/**
 * Why the list couldn't be loaded: the site couldn't be reached, it has no
 * list (the build couldn't draw one), or the list it has isn't valid.
 */
export type ListFailure = 'unreachable' | 'missing' | 'invalid';

export type ListLoad =
	| { readonly list: PlatformList; readonly failure: null }
	| { readonly list: null; readonly failure: ListFailure };

const PLATFORMS_URL = '/platforms.json';

/** Load the list the build drew, saying why when it can't be had. */
export async function loadPlatformList(fetchFile: typeof fetch): Promise<ListLoad> {
	let response: Response;
	try {
		response = await fetchFile(PLATFORMS_URL);
	} catch {
		// No signal, or the request was cut off.
		return { list: null, failure: 'unreachable' };
	}
	if (response.status === 404) {
		return { list: null, failure: 'missing' };
	}
	if (!response.ok) {
		return { list: null, failure: 'unreachable' };
	}
	let body: unknown;
	try {
		body = await response.json();
	} catch {
		return { list: null, failure: 'invalid' };
	}
	const list = parsePlatformList(body);
	return list === null ? { list: null, failure: 'invalid' } : { list, failure: null };
}
