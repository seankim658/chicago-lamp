import { describe, expect, it } from 'vitest';
import {
	chicagoTime,
	dateSpan,
	dayLabel,
	dayRange,
	duckdbQuery,
	formatBytes,
	formatCount,
	formatPercent,
	formatRows,
	longDate,
	monthLabel,
	shortMonth
} from './format.ts';

describe('formatBytes', () => {
	it.each([
		[0, '0 kB'],
		[850_000, '850 kB'],
		[1_000_000, '1 MB'],
		[14_212_345, '14.2 MB'],
		[341_000_000, '341 MB'],
		[1_234_000_000, '1.23 GB']
	])('writes %i bytes as %s', (bytes, text) => {
		expect(formatBytes(bytes)).toBe(text);
	});
});

describe('formatRows', () => {
	it.each([
		[1, '1 row'],
		[950, '950 rows'],
		[212_345, '212K rows'],
		[1_068_752, '1.07M rows']
	])('writes %i rows as %s', (rows, text) => {
		expect(formatRows(rows)).toBe(text);
	});
});

describe('formatPercent', () => {
	it.each([
		[100, '100.00%'],
		[98.4, '98.40%'],
		[99.375, '99.38%']
	])('writes %d as %s', (percent, text) => {
		expect(formatPercent(percent)).toBe(text);
	});
});

describe('dates', () => {
	it('labels a service date with its weekday, whatever the reader time zone', () => {
		expect(dayLabel('2026-12-18')).toBe('Fri 18 Dec');
		expect(dayLabel('2027-01-01')).toBe('Fri 1 Jan');
	});

	it('names a month in full and in short', () => {
		expect(monthLabel('2026-12')).toBe('December 2026');
		expect(shortMonth(1)).toBe('Jan');
		expect(shortMonth(9)).toBe('Sep');
		expect(shortMonth(12)).toBe('Dec');
	});

	it('gives a month span of days, or one day alone', () => {
		expect(dayRange(11, 31)).toBe('11 to 31');
		expect(dayRange(6, 6)).toBe('6');
	});

	it('gives the span of the archive, with years only when they differ', () => {
		expect(dateSpan('2026-12-11', '2026-12-18')).toBe('11 to 18 Dec');
		expect(dateSpan('2026-11-29', '2026-12-18')).toBe('29 Nov to 18 Dec');
		expect(dateSpan('2026-12-11', '2027-06-20')).toBe('11 Dec 2026 to 20 Jun 2027');
		expect(dateSpan('2026-12-18', '2026-12-18')).toBe('18 Dec');
	});

	it('writes a UTC time in Chicago time, across daylight saving', () => {
		expect(chicagoTime('2026-12-20T09:54:40Z')).toBe('20 Dec, 03:54');
		expect(chicagoTime('2027-06-20T09:54:40.5Z')).toBe('20 Jun, 04:54');
	});
});

describe('duckdbQuery', () => {
	it('queries the file at the address given', () => {
		const query = duckdbQuery('https://data.chicago-lamp.com/bus/events/2026-12-18.parquet');

		expect(query).toContain("FROM 'https://data.chicago-lamp.com/bus/events/2026-12-18.parquet'");
		expect(query).toMatch(/^SELECT route_id,/);
		expect(query.trimEnd().endsWith(';')).toBe(true);
	});
});

it('writes a count in full', () => {
	expect(formatCount(1_072_084)).toBe('1,072,084');
});

it('writes a service date in full, without shifting it a day', () => {
	expect(longDate('2026-12-01')).toBe('1 December 2026');
});
