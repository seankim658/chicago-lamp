import { afterEach, describe, expect, it, vi } from 'vitest';
import { NEW_SESSION, record, type Session } from './session.ts';
import { browserStore, loadSession, saveSession, type KeyValueStore } from './session-storage.ts';

const FIRST = '0b6c1f8e-4e0a-4c55-9a77-2f4a1d3c5e01';
const SECOND = '0b6c1f8e-4e0a-4c55-9a77-2f4a1d3c5e02';
const CHECK = { offsetMs: 1250, checkedUtcMs: 1_796_742_000_000 };

class MemoryStore implements KeyValueStore {
	readonly items = new Map<string, string>();

	getItem(key: string): string | null {
		return this.items.get(key) ?? null;
	}

	setItem(key: string, value: string): void {
		this.items.set(key, value);
	}
}

const BLOCKED: KeyValueStore = {
	getItem: () => {
		throw new DOMException('blocked', 'SecurityError');
	},
	setItem: () => {
		throw new DOMException('full', 'QuotaExceededError');
	}
};

function session(): Session {
	const started: Session = {
		...NEW_SESSION,
		consentVersion: 'v1',
		stationId: '40380',
		stopIds: ['30074', '30075'],
		clock: CHECK
	};
	const tap = { stopId: '30074', routeId: 'G', localMs: CHECK.checkedUtcMs };
	return record(record(started, tap, FIRST), { ...tap, routeId: null }, SECOND);
}

function storedWith(change: (stored: Record<string, unknown>) => void): MemoryStore {
	const store = new MemoryStore();
	saveSession(store, session());
	const stored = JSON.parse(store.items.get('station-check')!);
	change(stored);
	store.items.set('station-check', JSON.stringify(stored));
	return store;
}

describe('saveSession and loadSession', () => {
	it('bring back everything but Undo', () => {
		const store = new MemoryStore();

		expect(saveSession(store, session())).toBe(true);

		expect(loadSession(store)).toEqual({
			session: { ...session(), undoableId: null },
			droppedRecordings: 0,
			unreadable: false
		});
	});

	it('start a new session when nothing is stored', () => {
		expect(loadSession(new MemoryStore())).toEqual({
			session: NEW_SESSION,
			droppedRecordings: 0,
			unreadable: false
		});
	});

	it('report storage the browser blocks', () => {
		expect(saveSession(BLOCKED, session())).toBe(false);
		expect(loadSession(BLOCKED).session).toEqual(NEW_SESSION);
	});
});

describe('loadSession', () => {
	it.each([
		['text that is not JSON', 'recordings'],
		['a list', '[]'],
		['another version', JSON.stringify({ version: 2, recordings: [] })]
	])('reports %s as unreadable', (_name, text) => {
		const store = new MemoryStore();
		store.items.set('station-check', text);

		expect(loadSession(store)).toEqual({
			session: NEW_SESSION,
			droppedRecordings: 0,
			unreadable: true
		});
	});

	it.each([
		['an ID that is not a UUID', { observationId: 'train-1' }],
		['an empty platform', { stopId: '' }],
		['an empty line', { routeId: '' }],
		['a time that is not whole', { observedUtcMs: 1.5 }],
		['a clock check after the train', { clockCheckedUtcMs: CHECK.checkedUtcMs + 60_000 }]
	])('leaves out and counts a recording with %s', (_name, change) => {
		const store = storedWith((stored) => {
			const recordings = stored.recordings as Record<string, unknown>[];
			Object.assign(recordings[0], change);
		});

		const loaded = loadSession(store);

		expect(loaded.session.recordings.map((r) => r.observationId)).toEqual([SECOND]);
		expect(loaded.droppedRecordings).toBe(1);
	});

	it('keeps only the platforms that are text', () => {
		const store = storedWith((stored) => {
			stored.stopIds = ['30074', 30075, ''];
		});

		expect(loadSession(store).session.stopIds).toEqual(['30074']);
	});

	it('drops a malformed clock check and keeps the rest', () => {
		const store = storedWith((stored) => {
			stored.clock = { offsetMs: 'soon' };
		});

		const loaded = loadSession(store).session;

		expect(loaded.clock).toBeNull();
		expect(loaded.recordings).toHaveLength(2);
	});
});

describe('browserStore', () => {
	afterEach(() => {
		vi.unstubAllGlobals();
	});

	it('refuses everything when the browser blocks its storage', () => {
		vi.stubGlobal('window', {
			get localStorage(): Storage {
				throw new DOMException('blocked', 'SecurityError');
			}
		});

		const store = browserStore();

		expect(saveSession(store, session())).toBe(false);
		expect(loadSession(store).session).toEqual(NEW_SESSION);
	});
});
