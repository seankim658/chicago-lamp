import { describe, expect, it } from 'vitest';
import type { Observation } from '../observations/csv.ts';
import type { Line, Platform } from './platform-list.ts';
import {
	clockStatus,
	csvFileName,
	defaultRoute,
	describeAge,
	formatTime,
	platformName,
	platformTitle,
	recordingRows,
	recordingsSummary
} from './recording-view.ts';

const BLUE: Line = { routeId: 'Blue', name: 'Blue', color: '#00A1DE' };
const BROWN: Line = { routeId: 'Brn', name: 'Brown', color: '#62361B' };
const GREEN: Line = { routeId: 'G', name: 'Green', color: '#009B3A' };
const ORANGE: Line = { routeId: 'Org', name: 'Orange', color: '#F9461C' };
const PURPLE: Line = { routeId: 'P', name: 'Purple', color: '#522398' };

function platform(stopId: string, label: string | null, lines: [Line, string[]][]): Platform {
	return {
		stopId,
		label,
		lines: lines.map(([line, destinations]) => ({ line, destinations }))
	};
}

const TO_OHARE = platform('30017', null, [[BLUE, ["O'Hare"]]]);
const TO_FOREST_PARK = platform('30018', null, [[BLUE, ['Forest Park']]]);
const ELEVATED = platform('30074', 'Elevated', [
	[GREEN, ['Cottage Grove', 'Ashland/63rd']],
	[BROWN, ['Loop']]
]);
const SUBWAY = platform('30374', 'Subway', [[BLUE, ['Forest Park']]]);

// A station whose two platforms serve the same lines, one each way.
const NORTHBOUND = platform('30257', null, [
	[BROWN, ['Kimball']],
	[PURPLE, ['Linden']]
]);
const SOUTHBOUND = platform('30258', null, [
	[BROWN, ['Loop']],
	[PURPLE, ['Loop']]
]);

// A station whose two platforms serve different lines.
const OUTER = platform('30383', null, [
	[BROWN, ['Kimball']],
	[GREEN, ['Harlem/Lake']]
]);
const INNER = platform('30384', null, [
	[ORANGE, ['Midway']],
	[GREEN, ['Ashland/63rd', 'Cottage Grove']]
]);

// 2026-12-08 12:04:05 in Chicago, six hours behind UTC in December.
const NOON = Date.UTC(2026, 11, 8, 18, 4, 5);

describe('clockStatus', () => {
	const CHECK = { offsetMs: 2000, checkedUtcMs: NOON };

	it('waits for a signal to make a first clock check', () => {
		expect(clockStatus(null, NOON, false)).toEqual({ kind: 'waiting' });
	});

	it('is checking the clock, not waiting, while there is a signal', () => {
		expect(clockStatus(null, NOON, true)).toEqual({ kind: 'checking' });
	});

	it('says how long ago the clock was checked, online or not', () => {
		expect(clockStatus(CHECK, NOON - 2000 + 20_000, true)).toEqual({
			kind: 'checked',
			ago: '20 seconds ago'
		});
		expect(clockStatus(CHECK, NOON - 2000 + 12 * 60_000, false)).toEqual({
			kind: 'offline',
			ago: '12 minutes ago'
		});
	});

	it('notices a phone clock set back since the check', () => {
		expect(clockStatus(CHECK, NOON - 2000 - 1, true)).toEqual({ kind: 'moved-back' });
	});
});

describe('describeAge', () => {
	it.each([
		[0, 'just now'],
		[4_999, 'just now'],
		[20_000, '20 seconds ago'],
		[60_000, '1 minute ago'],
		[59 * 60_000, '59 minutes ago'],
		[3 * 3_600_000, '3 hours ago']
	])('describes %i ms as "%s"', (ageMs, text) => {
		expect(describeAge(ageMs)).toBe(text);
	});
});

describe('platformTitle', () => {
	it('names platforms of one line by destination alone', () => {
		const chosen = [TO_OHARE, TO_FOREST_PARK];

		expect(platformTitle(TO_OHARE, chosen)).toBe("To O'Hare");
		expect(platformTitle(TO_FOREST_PARK, chosen)).toBe('To Forest Park');
	});

	it('names the line too when the chosen platforms serve different lines', () => {
		expect(platformTitle(SUBWAY, [ELEVATED, SUBWAY])).toBe('Blue to Forest Park');
	});

	it('names a platform of several lines by its label', () => {
		expect(platformTitle(ELEVATED, [ELEVATED, SUBWAY])).toBe('Elevated');
	});

	it('names a platform of several lines without a label by its lines', () => {
		const unlabelled = { ...ELEVATED, label: null };

		expect(platformTitle(unlabelled, [unlabelled])).toBe('Green\u00a0/ Brown');
	});

	it('names platforms with the same lines by where their trains go', () => {
		const chosen = [NORTHBOUND, SOUTHBOUND];

		expect(platformTitle(NORTHBOUND, chosen)).toBe('To Kimball or Linden');
		expect(platformTitle(SOUTHBOUND, chosen)).toBe('To Loop');
	});

	it('keeps naming platforms by their lines when the lines tell them apart', () => {
		// A no-break space before each slash keeps it off the start of a wrapped line.
		const chosen = [OUTER, INNER];

		expect(platformTitle(OUTER, chosen)).toBe('Brown\u00a0/ Green');
		expect(platformTitle(INNER, chosen)).toBe('Orange\u00a0/ Green');
	});

	it('names a line without destinations by its name', () => {
		const nowhere = platform('1', null, [[BLUE, []]]);

		expect(platformTitle(nowhere, [nowhere])).toBe('Blue');
	});
});

describe('defaultRoute', () => {
	it('fills in the only line at a platform, and none where there are several', () => {
		expect(defaultRoute(TO_OHARE)).toBe('Blue');
		expect(defaultRoute(ELEVATED)).toBeNull();
	});
});

describe('formatTime', () => {
	it('shows the time in Chicago, to the second', () => {
		expect(formatTime(NOON)).toBe('12:04:05 PM');
	});
});

function recording(
	stopId: string,
	observedUtcMs: number,
	routeId: string | null = null
): Observation {
	return {
		observationId: `0b6c1f8e-4e0a-4c55-9a77-${String(observedUtcMs).slice(-12)}`,
		stopId,
		routeId,
		observedUtcMs,
		clockOffsetMs: 0,
		clockCheckedUtcMs: observedUtcMs
	};
}

describe('platformName', () => {
	it('names a platform in full', () => {
		expect(platformName(TO_OHARE, [TO_OHARE, TO_FOREST_PARK])).toBe("Blue to O'Hare");
		expect(platformName(ELEVATED, [ELEVATED, SUBWAY])).toBe('Elevated');
	});

	it('tells apart platforms of its station that serve the same lines', () => {
		expect(platformName(SOUTHBOUND, [NORTHBOUND, SOUTHBOUND])).toBe('To Loop');
		expect(platformName(SOUTHBOUND, [SOUTHBOUND])).toBe('Brown\u00a0/ Purple');
	});
});

describe('recordingRows', () => {
	const LIST = {
		stations: [
			{ stationId: '40590', name: 'Damen (Blue)', platforms: [TO_OHARE, TO_FOREST_PARK] },
			{ stationId: '40380', name: 'Clark/Lake', platforms: [ELEVATED, SUBWAY] },
			{ stationId: '41320', name: 'Belmont', platforms: [NORTHBOUND, SOUTHBOUND] }
		]
	};

	it('lists the newest train first, with its time, platform and line', () => {
		const rows = recordingRows(
			[recording('30017', NOON - 60_000, 'Blue'), recording('30018', NOON, 'Blue')],
			LIST,
			'40590'
		);

		expect(rows.map((row) => [row.time, row.place])).toEqual([
			['12:04:05 PM', 'Blue to Forest Park'],
			['12:03:05 PM', "Blue to O'Hare"]
		]);
	});

	it('gives a line only where the platform has several, since the place names the only one', () => {
		const rows = recordingRows(
			[recording('30074', NOON, 'Brn'), recording('30374', NOON - 1000, 'Blue')],
			LIST,
			'40380'
		);

		expect(rows.map((row) => row.line?.name ?? null)).toEqual(['Brown', null]);
	});

	it('marks a missing line only where the platform has several', () => {
		const rows = recordingRows(
			[recording('30074', NOON), recording('30374', NOON - 1000)],
			LIST,
			'40380'
		);

		expect(rows.map((row) => row.lineMissing)).toEqual([true, false]);
	});

	it('names the station of a train recorded at another one', () => {
		const [row] = recordingRows([recording('30017', NOON, 'Blue')], LIST, '40380');

		expect(row?.place).toBe("Blue to O'Hare · Damen (Blue)");
	});

	it('tells apart platforms of one station that serve the same lines', () => {
		const rows = recordingRows(
			[recording('30257', NOON, 'P'), recording('30258', NOON - 1000, 'Brn')],
			LIST,
			'41320'
		);

		expect(rows.map((row) => row.place)).toEqual(['To Kimball or Linden', 'To Loop']);
	});

	it('names an unknown platform by its stop', () => {
		const [row] = recordingRows([recording('39999', NOON)], LIST, '40380');

		expect(row?.place).toBe('Platform 39999');
	});
});

describe('recordingsSummary', () => {
	it('counts trains and platforms and gives the span of times', () => {
		const recordings = [
			recording('30017', NOON),
			recording('30018', NOON - 12 * 60_000),
			recording('30017', NOON - 5 * 60_000)
		];

		expect(recordingsSummary(recordings, 'Damen (Blue)')).toBe(
			'3 trains at Damen (Blue), on 2 platforms, from 11:52 AM to 12:04 PM.'
		);
	});

	it('gives one time for one train', () => {
		expect(recordingsSummary([recording('30017', NOON)], 'Damen (Blue)')).toBe(
			'1 train at Damen (Blue), at 12:04 PM.'
		);
	});

	it('says when nothing is recorded', () => {
		expect(recordingsSummary([], 'Damen (Blue)')).toBe('No trains recorded yet.');
	});
});

describe('csvFileName', () => {
	it('dates the file by the date in Chicago', () => {
		// 00:30 UTC on 9 December is still 8 December in Chicago.
		expect(csvFileName(Date.UTC(2026, 11, 9, 0, 30))).toBe('station-check-2026-12-08.csv');
	});
});
