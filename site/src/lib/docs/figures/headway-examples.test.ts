import { describe as group, expect, it } from 'vitest';
import {
	describe,
	HEADWAY_EXAMPLES,
	HEADWAY_SPAN_SECONDS,
	minutesText,
	reasonText,
	timeOfDay,
	type HeadwayExample
} from './headway-examples.ts';

function exampleById(id: string): HeadwayExample {
	const found = HEADWAY_EXAMPLES.find((item) => item.id === id);
	if (found === undefined) {
		throw new Error(`no example is named ${id}`);
	}
	return found;
}

function table(id: string): (string | null)[][] {
	const item = exampleById(id);
	return item.rows.map((row) => [
		row.bus,
		row.departure === null ? null : timeOfDay(row.departure),
		row.headway === null ? null : minutesText(row.headway),
		row.reason === null ? null : reasonText(item, row.reason)
	]);
}

group('the headway examples', () => {
	it('gives every bus seen at the stop its headway', () => {
		expect(table('seen')).toEqual([
			['A', '8:06', null, 'First at the stop'],
			['B', '8:15', '9 min', null],
			['C', '8:27', '12 min', null],
			['D', '8:36', '9 min', null]
		]);
	});

	it('leaves the headway past the unseen bus null', () => {
		expect(table('unseen')).toEqual([
			['A', '8:06', null, 'First at the stop'],
			['B', null, null, 'No time at the stop'],
			['C', '8:27', null, 'Bus B could have left between, unseen'],
			['D', '8:36', '9 min', null]
		]);
	});

	it('leaves the headway past the other service date bus null, and lists no row for it', () => {
		expect(table('other')).toEqual([
			['A', '2:41', null, 'First at the stop'],
			['C', '2:59', null, 'A bus of another service date was out'],
			['D', '3:08', '9 min', null]
		]);
	});

	it('puts every departure inside the stretch of time the chart draws', () => {
		for (const item of HEADWAY_EXAMPLES) {
			const inside = item.rows.every(
				(row) =>
					row.departure === null ||
					(row.departure > item.start && row.departure < item.start + HEADWAY_SPAN_SECONDS)
			);

			expect(inside).toBe(true);
		}
	});

	it('describes each bus and its headway', () => {
		expect(describe(exampleById('unseen'))).toBe(
			'Bus A leaves at 8:06, with no headway: first at the stop. ' +
				'Bus B has no time at the stop. ' +
				'Bus C leaves at 8:27, with no headway: bus B could have left between, unseen. ' +
				'Bus D leaves at 8:36, 9 min after the bus before.'
		);
	});
});
