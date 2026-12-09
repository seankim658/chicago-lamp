import { describe, expect, it } from 'vitest';
import { observationsCsv } from '../observations/csv.ts';
import {
	NEW_SESSION,
	agree,
	choosePlatforms,
	chooseStation,
	clearRecordings,
	keepClockCheck,
	record,
	recordBlock,
	remove,
	setLine,
	undo,
	type Session
} from './session.ts';

const FIRST = '0b6c1f8e-4e0a-4c55-9a77-2f4a1d3c5e01';
const SECOND = '0b6c1f8e-4e0a-4c55-9a77-2f4a1d3c5e02';
const THIRD = '0b6c1f8e-4e0a-4c55-9a77-2f4a1d3c5e03';
const CHECK = { offsetMs: 1250, checkedUtcMs: 1_796_742_000_000 };
const LOCAL = CHECK.checkedUtcMs - CHECK.offsetMs;

function ready(): Session {
	const session = chooseStation(agree(NEW_SESSION, 'v1'), '40380');
	return keepClockCheck(choosePlatforms(session, ['30074', '30075']), CHECK);
}

function tap(localMs: number, routeId: string | null = null, stopId = '30074') {
	return { stopId, routeId, localMs };
}

function recordThree(): Session {
	let session = record(ready(), tap(LOCAL + 60_000, 'G'), FIRST);
	session = record(session, tap(LOCAL + 120_000), SECOND);
	return record(session, tap(LOCAL + 180_000, 'Brn'), THIRD);
}

function ids(session: Session): string[] {
	return session.recordings.map((recording) => recording.observationId);
}

describe('record', () => {
	it('corrects the tap by the clock check and keeps the check with it', () => {
		const session = record(ready(), tap(LOCAL + 60_000, 'G'), FIRST);

		expect(session.recordings).toEqual([
			{
				observationId: FIRST,
				stopId: '30074',
				routeId: 'G',
				observedUtcMs: CHECK.checkedUtcMs + 60_000,
				clockOffsetMs: 1250,
				clockCheckedUtcMs: CHECK.checkedUtcMs
			}
		]);
	});

	it('writes recordings the CSV writer accepts', () => {
		expect(() => observationsCsv(recordThree().recordings)).not.toThrow();
	});

	it('refuses a tap before any clock check', () => {
		const session = agree(NEW_SESSION, 'v1');

		expect(recordBlock(session, LOCAL)).toBe('no-clock-check');
		expect(() => record(session, tap(LOCAL), FIRST)).toThrow('no-clock-check');
	});

	it('refuses a tap that lands before the clock check, since the phone was set back', () => {
		expect(recordBlock(ready(), LOCAL - 1)).toBe('clock-moved-back');
		expect(() => record(ready(), tap(LOCAL - 1), FIRST)).toThrow('clock-moved-back');
	});

	it('allows a tap at the moment of the clock check', () => {
		expect(recordBlock(ready(), LOCAL)).toBeNull();
	});
});

describe('undo', () => {
	it('removes the latest recording', () => {
		expect(ids(undo(recordThree()))).toEqual([FIRST, SECOND]);
	});

	it('removes only one recording, however often it is pressed', () => {
		expect(ids(undo(undo(recordThree())))).toEqual([FIRST, SECOND]);
	});

	it('does nothing once the latest recording was deleted another way', () => {
		const session = remove(recordThree(), THIRD);

		expect(undo(session)).toBe(session);
	});
});

describe('setLine', () => {
	it('sets and clears the line of one recording', () => {
		const changed = setLine(recordThree(), SECOND, 'G');
		const cleared = setLine(changed, FIRST, null);

		expect(cleared.recordings.map((recording) => recording.routeId)).toEqual([null, 'G', 'Brn']);
	});
});

describe('remove', () => {
	it('deletes one recording and keeps Undo for the latest', () => {
		const session = remove(recordThree(), FIRST);

		expect(ids(session)).toEqual([SECOND, THIRD]);
		expect(session.undoableId).toBe(THIRD);
	});
});

describe('clearRecordings', () => {
	it('clears the trains but keeps consent, place and clock check', () => {
		const session = clearRecordings(recordThree());

		expect(session).toEqual({ ...ready(), recordings: [], undoableId: null });
	});
});

describe('chooseStation', () => {
	it('leaves the platform to be chosen again', () => {
		const session = chooseStation(ready(), '40630');

		expect(session.stationId).toBe('40630');
		expect(session.stopIds).toEqual([]);
	});
});

describe('chooseStation again', () => {
	it('keeps the platforms when the station is the same', () => {
		expect(chooseStation(ready(), '40380').stopIds).toEqual(['30074', '30075']);
	});
});

describe('choosePlatforms', () => {
	it('keeps each platform once, in the order chosen', () => {
		const session = choosePlatforms(NEW_SESSION, ['30075', '30074', '30075']);

		expect(session.stopIds).toEqual(['30075', '30074']);
	});
});

describe('recording at several platforms', () => {
	it('records each train at the platform it stopped at', () => {
		let session = record(ready(), tap(LOCAL + 60_000, 'Brn', '30075'), FIRST);
		session = record(session, tap(LOCAL + 70_000, 'G', '30074'), SECOND);

		expect(session.recordings.map((recording) => recording.stopId)).toEqual(['30075', '30074']);
	});

	it('refuses a tap at a platform that was not chosen', () => {
		expect(() => record(ready(), tap(LOCAL, null, '30374'), FIRST)).toThrow('30374');
	});
});
