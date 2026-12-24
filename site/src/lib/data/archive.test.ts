import { describe, expect, it } from 'vitest';
import {
	coverageLevel,
	coverageWeeks,
	feedPercent,
	isRebuilt,
	monthSummaries,
	splitRecent
} from './archive.ts';
import type { FeedCoverage, Mode, PublishedFile, ServiceDate } from './manifest.ts';

const BUS_FEEDS = ['bus_vehicles', 'gtfsrt_vehicle_positions'];
const RAIL_FEEDS = ['train_positions', 'gtfsrt_vehicle_positions'];

function coverage(feed: string, percent: number): FeedCoverage {
	return { feed, scheduledPolls: 100, successfulPolls: Math.floor(percent), percent };
}

function events(
	mode: Mode,
	date: string,
	percents: number[] | null,
	sizeBytes = 10
): PublishedFile {
	const feeds = mode === 'bus' ? BUS_FEEDS : RAIL_FEEDS;
	return {
		path: `${mode}/events/${date}.parquet`,
		kind: 'events',
		mode,
		serviceDate: date,
		rows: 1,
		sizeBytes,
		pipelineVersion: '0.1.0',
		writtenAt: '2026-12-20T09:54:40Z',
		coverage: percents === null ? null : percents.map((percent, i) => coverage(feeds[i]!, percent))
	};
}

function trips(mode: Mode, date: string, sizeBytes = 1): PublishedFile {
	return {
		...events(mode, date, null, sizeBytes),
		path: `${mode}/trip_coverage/${date}.parquet`,
		kind: 'trip_coverage'
	};
}

/** A date with every file, each feed at the percentages given, bus feeds first. */
function day(date: string, bus = [100, 100], rail = [100, 100]): ServiceDate {
	return {
		date,
		busEvents: events('bus', date, bus),
		railEvents: events('rail', date, rail),
		busTrips: trips('bus', date),
		railTrips: trips('rail', date)
	};
}

/** Dates from `last` back to `first`, newest first, as the manifest's dates come. */
function daysBetween(first: string, last: string): ServiceDate[] {
	const dates: ServiceDate[] = [];
	for (let time = Date.parse(last); time >= Date.parse(first); time -= 86_400_000) {
		dates.push(day(new Date(time).toISOString().slice(0, 10)));
	}
	return dates;
}

describe('splitRecent', () => {
	it('keeps the 14 days ending at the newest date as recent', () => {
		const { recent, older } = splitRecent(daysBetween('2026-11-01', '2026-12-18'));

		expect(recent.map((each) => each.date)).toEqual(
			daysBetween('2026-12-05', '2026-12-18').map((each) => each.date)
		);
		expect(older[0]?.date).toBe('2026-12-04');
		expect(older.at(-1)?.date).toBe('2026-11-01');
	});

	it('counts days by the calendar, so a missing date shortens the recent list', () => {
		const dates = daysBetween('2026-11-20', '2026-12-18').filter(
			(each) => each.date !== '2026-12-10'
		);

		expect(splitRecent(dates).recent).toHaveLength(13);
	});

	it('leaves nothing older while the archive is under 14 days old', () => {
		const { recent, older } = splitRecent(daysBetween('2026-12-11', '2026-12-18'));

		expect(recent).toHaveLength(8);
		expect(older).toEqual([]);
	});

	it('splits no dates into two empty lists', () => {
		expect(splitRecent([])).toEqual({ recent: [], older: [] });
	});
});

describe('isRebuilt', () => {
	it.each([
		['2026-12-18', true],
		['2026-12-16', true],
		['2026-12-15', false]
	])('says whether %s is among the three dates rebuilt each night', (date, rebuilt) => {
		expect(isRebuilt(date, '2026-12-18')).toBe(rebuilt);
	});
});

describe('feedPercent', () => {
	it("gives the feed's percentage", () => {
		expect(feedPercent(events('bus', '2026-12-16', [98.4, 99.1]), 'bus_vehicles')).toBe(98.4);
	});

	it('gives null for a missing file, missing coverage or a feed the file does not report', () => {
		expect(feedPercent(null, 'bus_vehicles')).toBeNull();
		expect(feedPercent(events('bus', '2026-12-16', null), 'bus_vehicles')).toBeNull();
		expect(feedPercent(events('bus', '2026-12-16', [100, 100]), 'train_positions')).toBeNull();
	});
});

describe('coverageLevel', () => {
	it.each([
		[[100, 100], 'full'],
		[[100, 99.5], 'high'],
		[[99.49, 100], 'warning'],
		[[95, 100], 'warning'],
		[[100, 94.99], 'low']
	] as const)("shades a date by the mode's lowest feed, %j", (percents, level) => {
		expect(coverageLevel(day('2026-12-16', [...percents]), 'bus')).toBe(level);
		expect(coverageLevel(day('2026-12-16', [100, 100], [...percents]), 'rail')).toBe(level);
	});

	it("leaves one mode's shade out of the other's", () => {
		const date = day('2026-12-16', [100, 100], [90, 100]);

		expect(coverageLevel(date, 'bus')).toBe('full');
		expect(coverageLevel(date, 'rail')).toBe('low');
	});

	it.each([
		['busEvents', 'bus'],
		['busTrips', 'bus'],
		['railEvents', 'rail'],
		['railTrips', 'rail']
	] as const)('marks a date without %s missing for %s alone', (file, mode) => {
		const date = { ...day('2026-12-11'), [file]: null };
		const other = mode === 'bus' ? 'rail' : 'bus';

		expect(coverageLevel(date, mode)).toBe('missing');
		expect(coverageLevel(date, other)).toBe('full');
	});

	it('marks a date whose coverage could not be worked out as unknown', () => {
		const date = { ...day('2026-12-16'), railEvents: events('rail', '2026-12-16', null) };

		expect(coverageLevel(date, 'rail')).toBe('unknown');
		expect(coverageLevel(date, 'bus')).toBe('full');
	});

	it('marks a date whose event file lists no feeds as unknown', () => {
		const date = { ...day('2026-12-16'), busEvents: events('bus', '2026-12-16', []) };

		expect(coverageLevel(date, 'bus')).toBe('unknown');
	});
});

describe('monthSummaries', () => {
	it('summarises each month, newest first, with its dates newest first', () => {
		const months = monthSummaries(daysBetween('2026-11-29', '2026-12-02'));

		expect(months.map((month) => month.month)).toEqual(['2026-12', '2026-11']);
		expect(months[0]?.dates.map((each) => each.date)).toEqual(['2026-12-02', '2026-12-01']);
		expect(months[1]).toMatchObject({ firstDay: 29, lastDay: 30, dateCount: 2 });
	});

	it("gives each feed's lowest day and the month's total size", () => {
		const dates = [
			day('2026-12-17', [100, 99.2], [100, 100]),
			day('2026-12-16', [98.4, 100], [99.31, 99.38])
		];

		const [month] = monthSummaries(dates);

		expect(month?.lowest).toEqual({
			busVehicles: 98.4,
			busGtfsrt: 99.2,
			trainPositions: 99.31,
			railGtfsrt: 99.38
		});
		expect(month?.sizeBytes).toBe(2 * (10 + 10 + 1 + 1));
	});

	it('gives null as the lowest for a feed no file of the month reports', () => {
		const dates = [{ ...day('2026-12-11'), railEvents: null }];

		const [month] = monthSummaries(dates);

		expect(month?.lowest.trainPositions).toBeNull();
		expect(month?.lowest.busVehicles).toBe(100);
	});

	it('gives no months for no dates', () => {
		expect(monthSummaries([])).toEqual([]);
	});
});

describe('coverageWeeks', () => {
	const dates = [day('2026-12-18'), { ...day('2026-12-11'), railEvents: null }];
	const weeks = coverageWeeks(dates, 'rail');
	const allDays = weeks.flatMap((week) => week.days);

	function levelOf(date: string): string | undefined {
		return allDays.find((each) => each.date === date)?.level;
	}

	it('shows 53 weeks of seven days, Monday first, ending with the newest date', () => {
		expect(weeks).toHaveLength(53);
		expect(weeks.every((week) => week.days.length === 7)).toBe(true);
		expect(allDays[0]?.date).toBe('2025-12-15');
		expect(allDays.at(-1)?.date).toBe('2026-12-20');
		expect(new Date(`${allDays[0]?.date}T00:00:00Z`).getUTCDay()).toBe(1);
	});

	it('ends with the newest date itself when that date is a Sunday', () => {
		const sundayWeeks = coverageWeeks([day('2026-12-20')], 'bus');

		expect(sundayWeeks.at(-1)?.days.at(-1)).toEqual({ date: '2026-12-20', level: 'full' });
	});

	it("shades each date the archive holds by the mode's files", () => {
		const busDays = coverageWeeks(dates, 'bus').flatMap((week) => week.days);

		expect(levelOf('2026-12-18')).toBe('full');
		expect(levelOf('2026-12-11')).toBe('missing');
		expect(busDays.find((each) => each.date === '2026-12-11')?.level).toBe('full');
	});

	it('marks a date between the first and newest that the manifest skips as missing', () => {
		expect(levelOf('2026-12-14')).toBe('missing');
	});

	it('leaves days before the archive began and after the newest date blank', () => {
		expect(levelOf('2026-12-10')).toBe('outside');
		expect(levelOf('2026-12-19')).toBe('outside');
	});

	it('labels the week holding the first of each month with its month', () => {
		const labelled = weeks.filter((week) => week.month !== null);

		expect(labelled).toHaveLength(12);
		expect(weeks.find((week) => week.days.some((each) => each.date === '2026-12-01'))?.month).toBe(
			12
		);
	});

	it('shows no weeks for no dates', () => {
		expect(coverageWeeks([], 'bus')).toEqual([]);
	});
});
