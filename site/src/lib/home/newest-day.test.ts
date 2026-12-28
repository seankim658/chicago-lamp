import { expect, it } from 'vitest';
import type { Mode, PublishedFile, ServiceDate } from '#lib/data/manifest.ts';
import { newestDay } from './newest-day.ts';

function events(date: string, mode: Mode): PublishedFile {
	return {
		path: `${mode}/events/${date}.parquet`,
		kind: 'events',
		mode,
		serviceDate: date,
		rows: 10,
		sizeBytes: 100,
		pipelineVersion: '0.2.0',
		writtenAt: '2026-12-27T10:59:32Z',
		coverage: null
	};
}

function serviceDate(date: string, modes: readonly Mode[]): ServiceDate {
	return {
		date,
		busEvents: modes.includes('bus') ? events(date, 'bus') : null,
		railEvents: modes.includes('rail') ? events(date, 'rail') : null,
		busTrips: null,
		railTrips: null
	};
}

it('takes the newest date when it has both files', () => {
	const dates = [
		serviceDate('2026-12-25', ['bus', 'rail']),
		serviceDate('2026-12-24', ['bus', 'rail'])
	];

	expect(newestDay(dates)?.date).toBe('2026-12-25');
});

it('passes over a date that lacks one of the files', () => {
	const dates = [
		serviceDate('2026-12-25', ['bus']),
		serviceDate('2026-12-24', ['rail']),
		serviceDate('2026-12-23', ['bus', 'rail'])
	];

	expect(newestDay(dates)?.date).toBe('2026-12-23');
});

it('gives nothing when no date has both', () => {
	expect(newestDay([])).toBeNull();
	expect(newestDay([serviceDate('2026-12-25', ['bus'])])).toBeNull();
});
