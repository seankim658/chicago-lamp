import { describe, expect, it, vi } from 'vitest';
import format from '../../../../packages/shared/lamp-schemas/src/lamp_schemas/observations.json';
import { observationsCsv, type Observation } from './csv.ts';

const HEADER =
	'format_version,observation_id,stop_id,route_id,observed_utc_ms,clock_offset_ms,' +
	'clock_checked_utc_ms';

const OBSERVATION: Observation = {
	observationId: '0b6f3c1e-2d4a-4f5b-9c8d-7e6f5a4b3c2d',
	stopId: '30074',
	routeId: 'Brn',
	observedUtcMs: 1796742245123,
	clockOffsetMs: -1250,
	clockCheckedUtcMs: 1796742203123
};

describe('observationsCsv', () => {
	it('names the shared format’s columns in its header', () => {
		expect(HEADER.split(',')).toEqual(format.columns.map((column) => column.name));
	});

	it('writes one row per observation, each line ended as RFC 4180 ends it', () => {
		const second = { ...OBSERVATION, observationId: '5a4b3c2d-1e0f-4a9b-8c7d-6e5f4a3b2c1d' };

		expect(observationsCsv([OBSERVATION, second])).toBe(
			`${HEADER}\r\n` +
				'1,0b6f3c1e-2d4a-4f5b-9c8d-7e6f5a4b3c2d,30074,Brn,1796742245123,-1250,1796742203123\r\n' +
				'1,5a4b3c2d-1e0f-4a9b-8c7d-6e5f4a3b2c1d,30074,Brn,1796742245123,-1250,1796742203123\r\n'
		);
	});

	it('writes only the header when there are no observations', () => {
		expect(observationsCsv([])).toBe(`${HEADER}\r\n`);
	});

	it('leaves the route empty when the observer gave none', () => {
		const row = observationsCsv([{ ...OBSERVATION, routeId: null }]).split('\r\n')[1];

		expect(row.split(',')[3]).toBe('');
	});

	it('quotes a value holding a comma or a quote', () => {
		const row = observationsCsv([{ ...OBSERVATION, stopId: 'a,"b"' }]).split('\r\n')[1];

		expect(row).toContain(',"a,""b""",');
	});

	it.each([
		['not a UUID', 'not-a-uuid'],
		['upper case', OBSERVATION.observationId.toUpperCase()],
		['without hyphens', OBSERVATION.observationId.replaceAll('-', '')]
	])('refuses an ID %s', (_name, observationId) => {
		expect(() => observationsCsv([{ ...OBSERVATION, observationId }])).toThrow(
			/observation_id must be a lower-case hyphenated UUID/
		);
	});

	it('refuses an empty platform', () => {
		expect(() => observationsCsv([{ ...OBSERVATION, stopId: '' }])).toThrow(/stop_id is required/);
	});

	it.each([
		['a fraction', 12.5],
		['not a number', Number.NaN],
		['too large to hold exactly', 2 ** 53]
	])('refuses a time that is %s', (_name, observedUtcMs) => {
		expect(() => observationsCsv([{ ...OBSERVATION, observedUtcMs }])).toThrow(
			/observed_utc_ms must be a whole number/
		);
	});

	it('refuses a clock offset that is not a whole number', () => {
		expect(() => observationsCsv([{ ...OBSERVATION, clockOffsetMs: 0.5 }])).toThrow(
			/clock_offset_ms must be a whole number/
		);
	});
});

describe('observationsCsv and the clock check', () => {
	it('accepts a check at the moment of the tap', () => {
		const atTap = { ...OBSERVATION, clockCheckedUtcMs: OBSERVATION.observedUtcMs };

		expect(() => observationsCsv([atTap])).not.toThrow();
	});

	it('refuses a check after the tap', () => {
		const late = { ...OBSERVATION, clockCheckedUtcMs: OBSERVATION.observedUtcMs + 1 };

		expect(() => observationsCsv([late])).toThrow(/clock_checked_utc_ms .* is after/);
	});
});

describe('observationsCsv with a changed format', () => {
	it('refuses to start until the writer is changed too', async () => {
		vi.resetModules();
		vi.doMock(
			'../../../../packages/shared/lamp-schemas/src/lamp_schemas/observations.json',
			() => ({ default: { ...format, version: 2 } })
		);
		const changed = await import('./csv.ts');

		expect(() => changed.observationsCsv([])).toThrow(/understands version 1/);
		vi.doUnmock('../../../../packages/shared/lamp-schemas/src/lamp_schemas/observations.json');
	});
});
