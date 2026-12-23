import { describe, expect, it } from 'vitest';
import { ManifestError, parseManifest, serviceDates, type Manifest } from './manifest.ts';

const NOTICE = 'This data is provided by the Chicago Transit Authority.';
const DICTIONARY = 'https://chicago-lamp.com/docs/data-dictionary';

function busEvents(day: string, overrides: Record<string, unknown> = {}): Record<string, unknown> {
	return {
		path: `bus/events/${day}.parquet`,
		kind: 'events',
		mode: 'bus',
		service_date: day,
		rows: 1200,
		size_bytes: 34000,
		pipeline_version: '0.1.0',
		written_at: '2026-12-20T09:54:40.123456Z',
		coverage: [
			{ feed: 'bus_vehicles', scheduled_polls: 2880, successful_polls: 2834, percent: 98.4 },
			{
				feed: 'gtfsrt_vehicle_positions',
				scheduled_polls: 1440,
				successful_polls: 1440,
				percent: 100
			}
		],
		...overrides
	};
}

function railEvents(day: string): Record<string, unknown> {
	return {
		...busEvents(day),
		path: `rail/events/${day}.parquet`,
		mode: 'rail',
		coverage: null
	};
}

function busTrips(day: string): Record<string, unknown> {
	return {
		...busEvents(day),
		path: `bus/trip_coverage/${day}.parquet`,
		kind: 'trip_coverage',
		coverage: null
	};
}

function railTrips(day: string): Record<string, unknown> {
	return { ...busTrips(day), path: `rail/trip_coverage/${day}.parquet`, mode: 'rail' };
}

function document(files: unknown[], overrides: Record<string, unknown> = {}): unknown {
	return {
		manifest_version: 1,
		generated_at: '2026-12-20T09:54:40Z',
		notice: NOTICE,
		dictionary: DICTIONARY,
		files,
		...overrides
	};
}

function parsed(files: unknown[]): Manifest {
	return parseManifest(document(files));
}

function refusal(value: unknown): string {
	try {
		parseManifest(value);
	} catch (error) {
		if (error instanceof ManifestError) return error.message;
		throw error;
	}
	throw new Error('the manifest was accepted');
}

describe('parseManifest', () => {
	it('reads every field of a manifest publishing wrote', () => {
		const manifest = parsed([busEvents('2026-12-18')]);

		expect(manifest).toEqual({
			generatedAt: '2026-12-20T09:54:40Z',
			notice: NOTICE,
			dictionary: DICTIONARY,
			files: [
				{
					path: 'bus/events/2026-12-18.parquet',
					kind: 'events',
					mode: 'bus',
					serviceDate: '2026-12-18',
					rows: 1200,
					sizeBytes: 34000,
					pipelineVersion: '0.1.0',
					writtenAt: '2026-12-20T09:54:40.123456Z',
					coverage: [
						{ feed: 'bus_vehicles', scheduledPolls: 2880, successfulPolls: 2834, percent: 98.4 },
						{
							feed: 'gtfsrt_vehicle_positions',
							scheduledPolls: 1440,
							successfulPolls: 1440,
							percent: 100
						}
					]
				}
			]
		});
	});

	it('reads a file listed without coverage', () => {
		const [file] = parsed([railEvents('2026-12-18')]).files;

		expect(file?.coverage).toBeNull();
	});

	it('reads a file with no rows and no pipeline version', () => {
		const [file] = parsed([busEvents('2026-12-18', { rows: 0, pipeline_version: null })]).files;

		expect(file?.rows).toBe(0);
		expect(file?.pipelineVersion).toBeNull();
	});

	it('reads a manifest that lists no files', () => {
		expect(parsed([]).files).toEqual([]);
	});

	it('leaves out a file of a kind or mode this page does not know', () => {
		const files = [
			busEvents('2026-12-18'),
			{ ...busEvents('2026-12-18'), path: 'bus/headways/2026-12-18.parquet', kind: 'headways' },
			{ ...busEvents('2026-12-18'), path: 'ferry/events/2026-12-18.parquet', mode: 'ferry' }
		];

		expect(parsed(files).files.map((file) => file.path)).toEqual(['bus/events/2026-12-18.parquet']);
	});

	it.each([
		['nothing', null, 'the manifest must be a JSON object, got null'],
		['a list', [], 'the manifest must be a JSON object, got a list'],
		[
			'another manifest version',
			document([], { manifest_version: 2 }),
			'manifest_version must be 1, got 2'
		],
		[
			'a generated time that is not a time',
			document([], { generated_at: 'yesterday' }),
			'generated_at must be a UTC time such as 2026-12-20T09:54:40Z, got "yesterday"'
		],
		['no notice', document([], { notice: undefined }), 'notice must be text, got nothing'],
		[
			'files that are not a list',
			document([], { files: {} }),
			'files must be a list, got an object'
		],
		['a file that is not an object', document(['x']), 'files[0] must be a JSON object, got "x"']
	])('refuses %s', (_name, value, message) => {
		expect(refusal(value)).toBe(message);
	});

	it.each([
		['a date that does not exist', { service_date: '2026-02-30' }, 'files[0].service_date'],
		['a date in another form', { service_date: '20261218' }, 'files[0].service_date'],
		['a negative row count', { rows: -1 }, 'files[0].rows'],
		['a fractional size', { size_bytes: 1.5 }, 'files[0].size_bytes'],
		['a pipeline version that is not text', { pipeline_version: 3 }, 'files[0].pipeline_version'],
		['a written time without a zone', { written_at: '2026-12-20T09:54:40' }, 'files[0].written_at'],
		['a path that does not match the file', { path: 'bus/events/x.parquet' }, 'files[0].path'],
		['coverage that is not a list', { coverage: 'full' }, 'files[0].coverage'],
		[
			'more successful polls than scheduled',
			{
				coverage: [
					{ feed: 'bus_vehicles', scheduled_polls: 10, successful_polls: 11, percent: 100 }
				]
			},
			'files[0].coverage[0].successful_polls'
		],
		[
			'a percentage over 100',
			{
				coverage: [
					{ feed: 'bus_vehicles', scheduled_polls: 10, successful_polls: 10, percent: 101 }
				]
			},
			'files[0].coverage[0].percent'
		],
		[
			'a feed with no name',
			{ coverage: [{ feed: '', scheduled_polls: 10, successful_polls: 10, percent: 100 }] },
			'files[0].coverage[0].feed'
		]
	])('refuses a file with %s, naming the field', (_name, overrides, field) => {
		expect(refusal(document([busEvents('2026-12-18', overrides)]))).toMatch(
			new RegExp(`^${field.replace(/[[\].]/g, '\\$&')} must `)
		);
	});

	it('refuses a path listed twice', () => {
		const files = [busEvents('2026-12-18'), busEvents('2026-12-18')];

		expect(refusal(document(files))).toBe(
			'files[1].path must be listed once, got "bus/events/2026-12-18.parquet" again'
		);
	});
});

describe('serviceDates', () => {
	it("gathers each date's files into one entry, newest first", () => {
		const manifest = parsed([
			busEvents('2026-12-17'),
			railEvents('2026-12-18'),
			busTrips('2026-12-17'),
			railTrips('2026-12-18'),
			busEvents('2026-12-18')
		]);

		const dates = serviceDates(manifest);

		expect(dates.map((day) => day.date)).toEqual(['2026-12-18', '2026-12-17']);
		expect(dates[0]?.busEvents?.path).toBe('bus/events/2026-12-18.parquet');
		expect(dates[0]?.railEvents?.path).toBe('rail/events/2026-12-18.parquet');
		expect(dates[0]?.railTrips?.path).toBe('rail/trip_coverage/2026-12-18.parquet');
		expect(dates[1]?.busTrips?.path).toBe('bus/trip_coverage/2026-12-17.parquet');
	});

	it('leaves a file the date has none of as null', () => {
		const [day] = serviceDates(parsed([busEvents('2026-12-11')]));

		expect(day).toEqual({
			date: '2026-12-11',
			busEvents: expect.objectContaining({ mode: 'bus' }),
			railEvents: null,
			busTrips: null,
			railTrips: null
		});
	});

	it('gives no dates for a manifest with no files', () => {
		expect(serviceDates(parsed([]))).toEqual([]);
	});
});
