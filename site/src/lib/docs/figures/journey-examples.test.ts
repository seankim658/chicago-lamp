import { describe as group, expect, it } from 'vitest';
import { describe, JOURNEY_EXAMPLES, readout } from './journey-examples.ts';

function exampleById(id: string) {
	const found = JOURNEY_EXAMPLES.find((item) => item.id === id);
	if (found === undefined) {
		throw new Error(`no example is named ${id}`);
	}
	return found;
}

function valuesOf(id: string) {
	return readout(exampleById(id)).map((cell) => cell.value);
}

group('the journey examples', () => {
	it('splits each trip by the reason its tab names', () => {
		const reasons = JOURNEY_EXAMPLES.map((item) => item.placed.flatMap((p) => p.reasons));

		expect(reasons).toEqual([['restart'], [], ['wait'], ['turn']]);
	});

	it('reads out a restart at 5:30 after an 11,600-foot fall', () => {
		expect(valuesOf('restart')).toEqual(['2', '5:30', 'Fell 11,600 ft, more than 2,500']);
	});

	it('reads out one journey for the GPS error', () => {
		expect(valuesOf('glitch')).toEqual(['1', null, 'A fall undone within 2 minutes']);
	});

	it('leaves the GPS error ping out at step 3, and no other', () => {
		const behind = exampleById('glitch').placed.filter((item) => item.behind);

		expect(behind.map((item) => item.ping.seconds)).toEqual([210]);
	});

	it('reads out a new journey after 39 minutes without a ping', () => {
		expect(valuesOf('wait')).toEqual(['2', '43:00', '39 minutes without a ping, more than 30']);
	});

	it('reads out a turn onto a pattern going the other way', () => {
		expect(valuesOf('turn')).toEqual(['2', '4:00', 'Moved onto a pattern going the other way']);
	});

	it('keeps every ping inside the stretches of time the chart draws', () => {
		for (const item of JOURNEY_EXAMPLES) {
			const inside = item.placed.every(({ ping }) =>
				item.spans.some(([from, to]) => ping.seconds >= from && ping.seconds <= to)
			);

			expect(inside).toBe(true);
		}
	});

	it('describes where the new journey begins and why', () => {
		expect(describe(exampleById('wait'))).toBe(
			'One trip ID. 39 minutes without a ping, more than 30, so a new journey begins at 43:00.'
		);
	});

	it('describes the GPS error as a ping left out at step 3', () => {
		expect(describe(exampleById('glitch'))).toContain('left out at step 3');
	});
});
