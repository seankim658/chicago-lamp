/**
 * How the data page arranges the published dates: the most recent in full,
 * the rest by month, and a year of dates as a calendar for each mode, shaded by
 * coverage.
 *
 * Every span counts back from the newest published date, not from today, so a
 * pause in publishing never empties the page.
 */

import type { Mode, PublishedFile, ServiceDate } from './manifest.ts';

/** Dates shown in full, the newest date included. */
export const RECENT_DAYS = 14;
/** Dates rewritten every night, the newest included, since each run republishes the two before. */
export const REBUILT_DAYS = 3;
/** Below this percentage, a feed's coverage is flagged. */
export const COVERAGE_WARNING_PERCENT = 99.5;
/** Below this percentage, a date is shaded darkest. */
export const COVERAGE_LOW_PERCENT = 95;
/** Weeks in the calendar, as many as a year can touch. */
export const CALENDAR_WEEKS = 53;

const DAY_MS = 86_400_000;

/**
 * How a mode's calendar shades a date. `outside` is before the archive began
 * or after its newest date. `missing` is a date without the mode's events or
 * trips file, and `unknown` one whose coverage couldn't be worked out.
 */
export type CoverageLevel = 'outside' | 'missing' | 'unknown' | 'full' | 'high' | 'warning' | 'low';

/** What each shade means, as the legend and each date's tooltip say it. */
export const COVERAGE_MEANINGS: Readonly<Record<CoverageLevel, string>> = {
	full: '100%',
	high: `${COVERAGE_WARNING_PERCENT} to 99.99%`,
	warning: `${COVERAGE_LOW_PERCENT} to ${COVERAGE_WARNING_PERCENT}%`,
	low: `under ${COVERAGE_LOW_PERCENT}%`,
	unknown: 'coverage unknown',
	missing: 'events or trips file missing',
	outside: 'outside the archive'
};

/** Each feed's lowest percentage in a month, or null when no file reports it. */
export interface LowestCoverage {
	readonly busVehicles: number | null;
	readonly busGtfsrt: number | null;
	readonly trainPositions: number | null;
	readonly railGtfsrt: number | null;
}

export interface MonthSummary {
	/** As YYYY-MM. */
	readonly month: string;
	/** Newest first. */
	readonly dates: readonly ServiceDate[];
	readonly firstDay: number;
	readonly lastDay: number;
	readonly dateCount: number;
	readonly lowest: LowestCoverage;
	readonly sizeBytes: number;
}

export interface CalendarDay {
	readonly date: string;
	readonly level: CoverageLevel;
}

export interface CalendarWeek {
	/** Monday first. */
	readonly days: readonly CalendarDay[];
	/** The month, 1 to 12, whose first day falls in this week, or null. */
	readonly month: number | null;
}

/** Split dates, newest first, into those of the last RECENT_DAYS and the older ones. */
export function splitRecent(dates: readonly ServiceDate[]): {
	recent: ServiceDate[];
	older: ServiceDate[];
} {
	const newest = dates[0]?.date;
	if (newest === undefined) return { recent: [], older: [] };
	const cutoff = addDays(newest, 1 - RECENT_DAYS);
	return {
		recent: dates.filter((each) => each.date >= cutoff),
		older: dates.filter((each) => each.date < cutoff)
	};
}

/** Whether publishing still rewrites the date each night, given the newest published date. */
export function isRebuilt(date: string, newest: string): boolean {
	return date >= addDays(newest, 1 - REBUILT_DAYS);
}

/** The feed's coverage percentage in the file, or null when the file doesn't report one. */
export function feedPercent(file: PublishedFile | null, feed: string): number | null {
	const entry = file?.coverage?.find((each) => each.feed === feed);
	return entry?.percent ?? null;
}

/** How the mode's calendar shades a published date, by the lowest coverage of the mode's feeds. */
export function coverageLevel(date: ServiceDate, mode: Mode): CoverageLevel {
	const [events, trips] =
		mode === 'bus' ? [date.busEvents, date.busTrips] : [date.railEvents, date.railTrips];
	if (events === null || trips === null) return 'missing';
	if (events.coverage === null || events.coverage.length === 0) return 'unknown';
	const lowest = Math.min(...events.coverage.map((each) => each.percent));
	if (lowest >= 100) return 'full';
	if (lowest >= COVERAGE_WARNING_PERCENT) return 'high';
	if (lowest >= COVERAGE_LOW_PERCENT) return 'warning';
	return 'low';
}

/** Summarise dates, newest first, by month, newest month first. */
export function monthSummaries(dates: readonly ServiceDate[]): MonthSummary[] {
	const byMonth = new Map<string, ServiceDate[]>();
	for (const date of dates) {
		const month = date.date.slice(0, 7);
		byMonth.set(month, [...(byMonth.get(month) ?? []), date]);
	}
	return [...byMonth.entries()].map(([month, monthDates]) => monthSummary(month, monthDates));
}

function monthSummary(month: string, dates: readonly ServiceDate[]): MonthSummary {
	const days = dates.map((each) => Number(each.date.slice(8)));
	return {
		month,
		dates,
		firstDay: Math.min(...days),
		lastDay: Math.max(...days),
		dateCount: dates.length,
		lowest: {
			busVehicles: lowestPercent(
				dates.map((each) => each.busEvents),
				'bus_vehicles'
			),
			busGtfsrt: lowestPercent(
				dates.map((each) => each.busEvents),
				'gtfsrt_vehicle_positions'
			),
			trainPositions: lowestPercent(
				dates.map((each) => each.railEvents),
				'train_positions'
			),
			railGtfsrt: lowestPercent(
				dates.map((each) => each.railEvents),
				'gtfsrt_vehicle_positions'
			)
		},
		sizeBytes: dates.flatMap(filesOf).reduce((total, file) => total + file.sizeBytes, 0)
	};
}

function lowestPercent(files: readonly (PublishedFile | null)[], feed: string): number | null {
	const percents = files.map((file) => feedPercent(file, feed)).filter((each) => each !== null);
	return percents.length === 0 ? null : Math.min(...percents);
}

function filesOf(date: ServiceDate): PublishedFile[] {
	const files = [date.busEvents, date.railEvents, date.busTrips, date.railTrips];
	return files.filter((file) => file !== null);
}

/** The mode's calendar weeks, oldest first, ending with the week of the newest date. */
export function coverageWeeks(dates: readonly ServiceDate[], mode: Mode): CalendarWeek[] {
	const newest = dates[0]?.date;
	const oldest = dates.at(-1)?.date;
	if (newest === undefined || oldest === undefined) return [];
	const byDate = new Map(dates.map((each) => [each.date, each]));
	const dayOf = (date: string): CalendarDay => {
		if (date < oldest || date > newest) return { date, level: 'outside' };
		const published = byDate.get(date);
		return { date, level: published === undefined ? 'missing' : coverageLevel(published, mode) };
	};
	const lastSunday = addDays(newest, 7 - weekday(newest));
	const firstMonday = addDays(lastSunday, 1 - CALENDAR_WEEKS * 7);
	const weeks: CalendarWeek[] = [];
	for (let week = 0; week < CALENDAR_WEEKS; week++) {
		const monday = addDays(firstMonday, week * 7);
		const days = [0, 1, 2, 3, 4, 5, 6].map((offset) => addDays(monday, offset));
		weeks.push({ days: days.map(dayOf), month: monthStarting(days) });
	}
	return weeks;
}

function monthStarting(days: readonly string[]): number | null {
	const first = days.find((date) => date.endsWith('-01'));
	return first === undefined ? null : Number(first.slice(5, 7));
}

/** Monday is 1 and Sunday 7. */
function weekday(date: string): number {
	return ((new Date(`${date}T00:00:00Z`).getUTCDay() + 6) % 7) + 1;
}

function addDays(date: string, days: number): string {
	const time = Date.parse(`${date}T00:00:00Z`) + days * DAY_MS;
	return new Date(time).toISOString().slice(0, 10);
}
