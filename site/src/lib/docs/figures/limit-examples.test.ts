import { describe, expect, it } from 'vitest';
import {
	atStop,
	describeLimit,
	LIMIT_EXAMPLES,
	LIMIT_SPAN_SECONDS,
	limitReadout,
	type LimitExample
} from './limit-examples.ts';

function exampleById(id: string): LimitExample {
	const found = LIMIT_EXAMPLES.find((item) => item.id === id);
	if (found === undefined) {
		throw new Error(`no example is named ${id}`);
	}
	return found;
}

function values(id: string): string[] {
	return limitReadout(exampleById(id)).map((cell) => cell.value);
}

describe('the known-limits examples', () => {
	it('finds when a path reaches and leaves a stop, including a wait there', () => {
		const path = [
			{ seconds: 0, feet: 0 },
			{ seconds: 60, feet: 600 },
			{ seconds: 90, feet: 600 },
			{ seconds: 150, feet: 1200 }
		];

		expect(atStop(path, 600)).toEqual({ arrival: 60, departure: 90 });
	});

	it('writes an arrival 1:30 early after a position jump', () => {
		expect(values('jump')).toEqual(['1:00', '2:30', '1:30 early']);
	});

	it('writes a departure 1:00 late from a frozen position', () => {
		expect(values('frozen')).toEqual(['2:30', '1:30', '1:00 late']);
	});

	it('keeps every ping and corner inside the stretch of time the chart draws', () => {
		for (const item of LIMIT_EXAMPLES) {
			const inside = [...item.pings, ...item.path].every(
				(point) => point.seconds >= 0 && point.seconds <= LIMIT_SPAN_SECONDS
			);

			expect(inside).toBe(true);
		}
	});

	it('describes how far off the time in the file is', () => {
		expect(describeLimit(exampleById('frozen'))).toBe(
			'The bus leaves the stop at 1:30, but Bus Tracker repeats the stop position until 2:30, ' +
				"then catches up. The stop's observed departure is 2:30, 1:00 late."
		);
	});
});
