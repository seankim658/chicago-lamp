import { describe, expect, it } from 'vitest';
import { clock } from './stop-timing.ts';
import { describeRun, TRAIN_EXAMPLES } from './train-arrival-examples.ts';

function exampleById(id: string) {
	const found = TRAIN_EXAMPLES.find((item) => item.id === id);
	if (found === undefined) {
		throw new Error(`no example is named ${id}`);
	}
	return found;
}

function arrivalsOf(id: string): [string, string | null][] {
	return exampleById(id).arrivals.map((arrival) => [
		arrival.station,
		arrival.time === null ? null : clock(arrival.time)
	]);
}

describe('the train-arrival examples', () => {
	it('times both arrivals of the ordinary run', () => {
		expect(arrivalsOf('arrival')).toEqual([
			['B', '1:15'],
			['C', '2:44']
		]);
	});

	it('leaves the arrival across the long gap without a time', () => {
		expect(arrivalsOf('gap')).toEqual([['B', null]]);
	});

	it('keeps the flicker station untimed and times the station before from the change that leaves it', () => {
		expect(arrivalsOf('flicker')).toEqual([
			['C', null],
			['B', '2:12']
		]);
	});

	it('describes the flicker for a screen reader', () => {
		expect(describeRun(exampleById('flicker'))).toContain('C keeps a row with no time');
	});
});
