/**
 * Keep the recording session in the browser's storage, so recordings survive
 * a reload or a closed tab, with or without a signal.
 *
 * Storage holds what the observer chose, the last clock check and the
 * recordings. Undo isn't kept, since it applies only to the tap just made.
 * A stored recording that isn't a valid observation is left out on loading
 * and counted, so the page can say some were lost.
 */

import { NEW_SESSION, type Session } from './session.ts';
import type { ClockCheck } from './clock.ts';
import type { Observation } from '../observations/csv.ts';

/** The part of the browser's `Storage` this module uses. */
export interface KeyValueStore {
	getItem(key: string): string | null;
	setItem(key: string, value: string): void;
}

export interface LoadedSession {
	readonly session: Session;
	/** Stored recordings left out because they weren't valid. */
	readonly droppedRecordings: number;
	/** True when something was stored but couldn't be read at all. */
	readonly unreadable: boolean;
}

type Fields = Record<string, unknown>;

const STORAGE_KEY = 'station-check';
const STORED_VERSION = 1;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

/** A store that refuses everything, as a browser with storage turned off does. */
const REFUSING_STORE: KeyValueStore = {
	getItem: () => {
		throw new Error('browser storage is turned off');
	},
	setItem: () => {
		throw new Error('browser storage is turned off');
	}
};

/** Return the browser's storage, or a store that refuses everything when the browser blocks it. */
export function browserStore(): KeyValueStore {
	try {
		return window.localStorage;
	} catch {
		return REFUSING_STORE;
	}
}

/** Save the session, returning false when the browser won't store it. */
export function saveSession(store: KeyValueStore, session: Session): boolean {
	const stored = {
		version: STORED_VERSION,
		consentVersion: session.consentVersion,
		stationId: session.stationId,
		stopIds: session.stopIds,
		clock: session.clock,
		recordings: session.recordings
	};
	try {
		store.setItem(STORAGE_KEY, JSON.stringify(stored));
		return true;
	} catch {
		// Storage is blocked or full. The page tells the observer.
		return false;
	}
}

export function loadSession(store: KeyValueStore): LoadedSession {
	const text = readStored(store);
	if (text === null) {
		return { session: NEW_SESSION, droppedRecordings: 0, unreadable: false };
	}
	const stored = parseJson(text);
	if (!isFields(stored) || stored.version !== STORED_VERSION) {
		return { session: NEW_SESSION, droppedRecordings: 0, unreadable: true };
	}
	const storedRecordings = Array.isArray(stored.recordings) ? stored.recordings : [];
	const recordings = storedRecordings.filter(isObservation);
	const session: Session = {
		consentVersion: textOrNull(stored.consentVersion),
		stationId: textOrNull(stored.stationId),
		stopIds: textList(stored.stopIds),
		clock: isClockCheck(stored.clock) ? stored.clock : null,
		recordings,
		undoableId: null
	};
	return {
		session,
		droppedRecordings: storedRecordings.length - recordings.length,
		unreadable: false
	};
}

function readStored(store: KeyValueStore): string | null {
	try {
		return store.getItem(STORAGE_KEY);
	} catch {
		// Storage is blocked, so nothing could have been stored.
		return null;
	}
}

function parseJson(text: string): unknown {
	try {
		return JSON.parse(text);
	} catch {
		return null;
	}
}

function isObservation(value: unknown): value is Observation {
	if (!isFields(value)) {
		return false;
	}
	const { observationId, stopId, routeId, observedUtcMs, clockOffsetMs, clockCheckedUtcMs } = value;
	return (
		typeof observationId === 'string' &&
		UUID.test(observationId) &&
		isText(stopId) &&
		(routeId === null || isText(routeId)) &&
		Number.isSafeInteger(observedUtcMs) &&
		Number.isSafeInteger(clockOffsetMs) &&
		Number.isSafeInteger(clockCheckedUtcMs) &&
		(clockCheckedUtcMs as number) <= (observedUtcMs as number)
	);
}

function isClockCheck(value: unknown): value is ClockCheck {
	return (
		isFields(value) &&
		Number.isSafeInteger(value.offsetMs) &&
		Number.isSafeInteger(value.checkedUtcMs)
	);
}

/** Return the list's text items, or an empty list when `value` isn't a list. */
function textList(value: unknown): string[] {
	return Array.isArray(value) ? value.filter(isText) : [];
}

function textOrNull(value: unknown): string | null {
	return isText(value) ? value : null;
}

function isText(value: unknown): value is string {
	return typeof value === 'string' && value !== '';
}

function isFields(value: unknown): value is Fields {
	return typeof value === 'object' && value !== null && !Array.isArray(value);
}
