import { describe as group, expect, it } from 'vitest';
import { describe, EXAMPLES, readout } from './stop-timing-examples.ts';

function exampleById(id: string) {
	const found = EXAMPLES.find((item) => item.id === id);
	if (found === undefined) {
		throw new Error(`no example is named ${id}`);
	}
	return found;
}

group('the stop-timing examples', () => {
	it('shows each way a stop is timed once', () => {
		expect(EXAMPLES.map((item) => item.result.method)).toEqual(['observed', 'interpolated', null]);
	});

	it('leaves the no-time example without a time because of the gap', () => {
		expect(exampleById('unknown').result).toMatchObject({ method: null, reason: 'gap' });
	});

	it('reads out arrival, departure and dwell for a bus seen at the stop', () => {
		expect(readout(exampleById('seen').result).map((cell) => cell.value)).toEqual([
			'1:00',
			'2:00',
			'1:00',
			'observed'
		]);
	});

	it('reads out one time and no dwell for a worked-out time', () => {
		expect(readout(exampleById('between').result).map((cell) => cell.value)).toEqual([
			'0:46',
			'0:46',
			null,
			'interpolated'
		]);
	});

	it('reads out null for every value of a stop with no time', () => {
		expect(readout(exampleById('unknown').result).map((cell) => cell.value)).toEqual([
			null,
			null,
			null,
			null
		]);
	});

	it('describes the gap that left a stop without a time', () => {
		expect(describe(exampleById('unknown'))).toContain('2:30 apart, more than 2 minutes');
	});
});
