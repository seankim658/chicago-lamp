import { describe, expect, it } from 'vitest';
import { minutesText, timeOfDay } from './headway-examples.ts';
import {
	describeTrains,
	TRAIN_HEADWAY_EXAMPLES,
	trainReasonText,
	type TrainHeadwayExample
} from './train-headway-examples.ts';

function exampleById(id: string): TrainHeadwayExample {
	const found = TRAIN_HEADWAY_EXAMPLES.find((item) => item.id === id);
	if (found === undefined) {
		throw new Error(`no example is named ${id}`);
	}
	return found;
}

function table(id: string): (string | null)[][] {
	const item = exampleById(id);
	return item.rows.map((row) => [
		row.run,
		row.arrival === null ? null : timeOfDay(row.arrival),
		row.headway === null ? null : minutesText(row.headway),
		row.reason === null ? null : trainReasonText(item, row.reason)
	]);
}

describe('the train headway examples', () => {
	it('gives every train seen at the platform its headway', () => {
		expect(table('seen')).toEqual([
			['401', '8:06', null, 'First at the platform'],
			['402', '8:14', '8 min', null],
			['403', '8:23', '9 min', null],
			['404', '8:31', '8 min', null]
		]);
	});

	it('leaves the headway past the unseen train null', () => {
		expect(table('unseen')).toEqual([
			['401', '8:06', null, 'First at the platform'],
			['402', null, null, 'No time at the platform'],
			['403', '8:23', null, 'Run 402 could have arrived between, unseen'],
			['404', '8:31', '8 min', null]
		]);
	});

	it('leaves the headway after a break in service null', () => {
		expect(table('long')).toEqual([
			['401', '1:06', null, 'First at the platform'],
			['402', '4:31', null, 'More than an hour after the train before'],
			['403', '4:41', '10 min', null]
		]);
	});

	it('keeps every report inside the stretches of time the chart draws', () => {
		for (const item of TRAIN_HEADWAY_EXAMPLES) {
			const inside = item.runs.every((run) =>
				run.reports.every((report) =>
					item.spans.some(([from, to]) => report.seconds >= from && report.seconds <= to)
				)
			);

			expect(inside).toBe(true);
		}
	});

	it('describes each run and its headway', () => {
		expect(describeTrains(exampleById('long'))).toBe(
			'Run 401 reaches the platform at 1:06, with no headway: first at the platform. ' +
				'Run 402 reaches the platform at 4:31, with no headway: more than an hour after the train before. ' +
				'Run 403 reaches the platform at 4:41, 10 min after the train before.'
		);
	});
});
