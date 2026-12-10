/**
 * What the record and review screens show: the clock's state, each
 * platform's name, recorded times and the file name.
 *
 * Times are shown in Chicago, where the trains run, whatever the phone's
 * own time zone.
 */

import type { ClockCheck } from './clock.ts';
import type { Observation } from '../observations/csv.ts';
import type { Line, Platform, PlatformList } from './platform-list.ts';
import { destinationsText } from './stations.ts';

/** One recorded train as the review list shows it. */
export interface RecordingRow {
	readonly observationId: string;
	readonly time: string;
	/** The platform in full, with its station when that isn't the current one. */
	readonly place: string;
	/** The train's line where its platform has several, since the place names a platform's only line. */
	readonly line: Line | null;
	/** True when the platform has several lines and none was given. */
	readonly lineMissing: boolean;
}

export type ClockStatus =
	| { readonly kind: 'checking' }
	| { readonly kind: 'waiting' }
	| { readonly kind: 'moved-back' }
	| { readonly kind: 'checked'; readonly ago: string }
	| { readonly kind: 'offline'; readonly ago: string };

const CHICAGO = 'America/Chicago';
const MINUTE_S = 60;
const HOUR_S = 60 * MINUTE_S;

const TIME = new Intl.DateTimeFormat('en-US', {
	timeZone: CHICAGO,
	hour: 'numeric',
	minute: '2-digit',
	second: '2-digit'
});
const SHORT_TIME = new Intl.DateTimeFormat('en-US', {
	timeZone: CHICAGO,
	hour: 'numeric',
	minute: '2-digit'
});
const DATE_PARTS = new Intl.DateTimeFormat('en-CA', {
	timeZone: CHICAGO,
	year: 'numeric',
	month: '2-digit',
	day: '2-digit'
});

/** Return the clock's state at the phone's time `localMs`. */
export function clockStatus(
	clock: ClockCheck | null,
	localMs: number,
	online: boolean
): ClockStatus {
	if (clock === null) {
		return online ? { kind: 'checking' } : { kind: 'waiting' };
	}
	const ageMs = localMs + clock.offsetMs - clock.checkedUtcMs;
	if (ageMs < 0) {
		return { kind: 'moved-back' };
	}
	const ago = describeAge(ageMs);
	return online ? { kind: 'checked', ago } : { kind: 'offline', ago };
}

/** Return an age such as "20 seconds ago" or "3 hours ago". */
export function describeAge(ageMs: number): string {
	const seconds = Math.max(0, Math.floor(ageMs / 1000));
	if (seconds < 5) {
		return 'just now';
	}
	if (seconds < MINUTE_S) {
		return `${seconds} seconds ago`;
	}
	if (seconds < HOUR_S) {
		return plural(Math.floor(seconds / MINUTE_S), 'minute') + ' ago';
	}
	return plural(Math.floor(seconds / HOUR_S), 'hour') + ' ago';
}

/**
 * Name a platform among the ones chosen, as briefly as still tells them apart.
 *
 * When every chosen platform has the same single line, its destination is
 * enough ("To O'Hare"). A platform with several lines is named as
 * `severalLinesName` describes.
 */
export function platformTitle(platform: Platform, chosen: readonly Platform[]): string {
	const [first] = platform.lines;
	if (platform.lines.length === 1 && first !== undefined) {
		const where = destinationsText(first.destinations);
		if (where !== '' && sameSingleLine(chosen)) {
			return `To ${where}`;
		}
		return where === '' ? first.line.name : `${first.line.name} to ${where}`;
	}
	return severalLinesName(platform, chosen);
}

/**
 * Name a platform in full, such as "Blue to O'Hare", told apart from the
 * other platforms of its station.
 */
export function platformName(platform: Platform, stationPlatforms: readonly Platform[]): string {
	return platform.lines.length > 1
		? severalLinesName(platform, stationPlatforms)
		: platformTitle(platform, []);
}

/**
 * Name a platform of several lines by its label, else by its lines. Where
 * another platform among `others` has the same lines, the lines can't tell
 * them apart, so it goes by where its trains go ("To Loop").
 */
function severalLinesName(platform: Platform, others: readonly Platform[]): string {
	if (platform.label !== null) {
		return platform.label;
	}
	const where = destinationsText(destinationsOf(platform));
	const twin = others.some(
		(other) => other.stopId !== platform.stopId && sameLines(other, platform)
	);
	if (twin && where !== '') {
		return `To ${where}`;
	}
	// A no-break space keeps each slash on the line of the name before it.
	return platform.lines.map(({ line }) => line.name).join('\u00a0/ ');
}

function destinationsOf(platform: Platform): string[] {
	const destinations = new Set<string>();
	for (const { destinations: each } of platform.lines) {
		each.forEach((destination) => destinations.add(destination));
	}
	return [...destinations];
}

function sameLines(a: Platform, b: Platform): boolean {
	const routes = new Set(a.lines.map(({ line }) => line.routeId));
	return a.lines.length === b.lines.length && b.lines.every(({ line }) => routes.has(line.routeId));
}

/** Return the recordings newest first, as the review list shows them. */
export function recordingRows(
	recordings: readonly Observation[],
	list: PlatformList,
	stationId: string | null
): RecordingRow[] {
	const places = placesByStop(list);
	const newestFirst = [...recordings].sort((a, b) => b.observedUtcMs - a.observedUtcMs);
	return newestFirst.map((recording) => {
		const found = places.get(recording.stopId);
		const lines = found?.platform.lines ?? [];
		const given = lines.find(({ line }) => line.routeId === recording.routeId)?.line ?? null;
		const line = lines.length > 1 ? given : null;
		let place =
			found === undefined
				? `Platform ${recording.stopId}`
				: platformName(found.platform, found.stationPlatforms);
		if (found !== undefined && found.stationId !== stationId) {
			place = `${place} · ${found.stationName}`;
		}
		return {
			observationId: recording.observationId,
			time: formatTime(recording.observedUtcMs),
			place,
			line,
			lineMissing: lines.length > 1 && line === null
		};
	});
}

interface Place {
	readonly platform: Platform;
	readonly stationId: string;
	readonly stationName: string;
	readonly stationPlatforms: readonly Platform[];
}

function placesByStop(list: PlatformList): Map<string, Place> {
	const places = new Map<string, Place>();
	for (const station of list.stations) {
		for (const platform of station.platforms) {
			places.set(platform.stopId, {
				platform,
				stationId: station.stationId,
				stationName: station.name,
				stationPlatforms: station.platforms
			});
		}
	}
	return places;
}

/** Return the line a tap at the platform gets without asking, which is its only line. */
export function defaultRoute(platform: Platform): string | null {
	const [only] = platform.lines;
	return platform.lines.length === 1 && only !== undefined ? only.line.routeId : null;
}

export function formatTime(utcMs: number): string {
	return TIME.format(utcMs);
}

/** Return a sentence such as "9 trains at Damen (Blue), on 2 platforms, from 11:52 AM to 12:04 PM." */
export function recordingsSummary(recordings: readonly Observation[], stationName: string): string {
	if (recordings.length === 0) {
		return 'No trains recorded yet.';
	}
	const times = recordings.map((recording) => recording.observedUtcMs);
	const platforms = new Set(recordings.map((recording) => recording.stopId)).size;
	const where = platforms > 1 ? `${stationName}, on ${platforms} platforms` : stationName;
	const first = SHORT_TIME.format(Math.min(...times));
	const last = SHORT_TIME.format(Math.max(...times));
	const when = first === last ? `at ${first}` : `from ${first} to ${last}`;
	return `${plural(recordings.length, 'train')} at ${where}, ${when}.`;
}

/** Return the download's name, dated by the Chicago date at `utcMs`. */
export function csvFileName(utcMs: number): string {
	return `station-check-${DATE_PARTS.format(utcMs)}.csv`;
}

function sameSingleLine(platforms: readonly Platform[]): boolean {
	const routes = new Set<string>();
	for (const platform of platforms) {
		if (platform.lines.length !== 1) {
			return false;
		}
		platform.lines.forEach(({ line }) => routes.add(line.routeId));
	}
	return routes.size === 1;
}

function plural(count: number, noun: string): string {
	return `${count} ${noun}${count === 1 ? '' : 's'}`;
}
