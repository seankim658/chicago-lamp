import { describe, expect, it } from 'vitest';
import { coverageBlocks, dayShare, type Journey } from './trip-coverage.ts';

function journey(start: number, changes: Partial<Journey> = {}): Journey {
	return { start, timedStops: 12, hasRouteAndDirection: true, ...changes };
}

describe('counting a day of trips against the schedule', () => {
	it('splits the service date into eight blocks of 3 hours from 3 a.m.', () => {
		expect(coverageBlocks([], []).map((block) => block.startHour)).toEqual([
			3, 6, 9, 12, 15, 18, 21, 24
		]);
	});

	it('counts a trip in the block it starts in, with the block start inclusive', () => {
		const blocks = coverageBlocks([5.99, 6], []);

		expect(blocks.slice(0, 2).map((block) => block.scheduled)).toEqual([1, 1]);
	});

	it('counts the hours after midnight as the end of the service date', () => {
		expect(coverageBlocks([26.5], [])[7].scheduled).toBe(1);
	});

	it('sees as many trips as the smaller of the scheduled trips and the journeys', () => {
		const blocks = coverageBlocks([7, 8], [journey(7)]);

		expect(blocks[1]).toMatchObject({ scheduled: 2, observed: 1, seen: 1, extras: 0 });
	});

	it('never lets an extra journey make up for a trip missed in another block', () => {
		const blocks = coverageBlocks([7, 10], [journey(7), journey(8)]);

		expect(blocks.slice(1, 3).map((block) => [block.seen, block.extras])).toEqual([
			[1, 1],
			[0, 0]
		]);
		expect(dayShare(blocks)).toEqual({ scheduled: 2, seen: 1 });
	});

	it('leaves out a journey with times at fewer than 5 stops as a fragment', () => {
		const blocks = coverageBlocks([7], [journey(7, { timedStops: 4 })]);

		expect(blocks[1]).toMatchObject({ observed: 0, seen: 0, fragments: 1 });
	});

	it('counts a journey with times at exactly 5 stops', () => {
		expect(coverageBlocks([7], [journey(7, { timedStops: 5 })])[1].seen).toBe(1);
	});

	it('leaves out a journey with no route or direction', () => {
		const blocks = coverageBlocks([7], [journey(7, { hasRouteAndDirection: false })]);

		expect(blocks[1]).toMatchObject({ observed: 0, fragments: 0 });
	});

	it('leaves out a journey that starts outside the service date', () => {
		const blocks = coverageBlocks([], [journey(2.5), journey(27)]);

		expect(blocks.every((block) => block.observed === 0)).toBe(true);
	});

	it('refuses a scheduled trip outside the service date', () => {
		expect(() => coverageBlocks([27], [])).toThrow(/between 3 and 27/);
	});
});
