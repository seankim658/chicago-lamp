import { describe, expect, it } from 'vitest';
import { coverageBlocks, dayShare, type ScheduledTrip } from './trip-coverage.ts';

function trip(start: number, changes: Partial<ScheduledTrip> = {}): ScheduledTrip {
	return { start, journeys: [12], cancelled: false, ...changes };
}

describe('counting a day of scheduled trips', () => {
	it('splits the service date into eight blocks of 3 hours from 3 a.m.', () => {
		expect(coverageBlocks([]).map((block) => block.startHour)).toEqual([
			3, 6, 9, 12, 15, 18, 21, 24
		]);
	});

	it('counts a trip in the block it starts in, with the block start inclusive', () => {
		const blocks = coverageBlocks([trip(5.99), trip(6)]);

		expect(blocks.slice(0, 2).map((block) => block.scheduled)).toEqual([1, 1]);
	});

	it('counts the hours after midnight as the end of the service date', () => {
		expect(coverageBlocks([trip(26.5)])[7].scheduled).toBe(1);
	});

	it('sees a trip a journey was matched to, and not one with no journey', () => {
		const blocks = coverageBlocks([trip(7), trip(8, { journeys: [] })]);

		expect(blocks[1]).toMatchObject({ scheduled: 2, seen: 1, cancelled: 0 });
	});

	it('sees a trip two journeys were matched to once', () => {
		const blocks = coverageBlocks([trip(7, { journeys: [6, 8] })]);

		expect(blocks[1]).toMatchObject({ scheduled: 1, seen: 1, extras: 1 });
	});

	it('does not see a trip matched only by a journey with times at fewer than 5 stops', () => {
		const blocks = coverageBlocks([trip(7, { journeys: [4] })]);

		expect(blocks[1]).toMatchObject({ seen: 0, fragments: 1 });
	});

	it('sees a trip matched by a journey with times at exactly 5 stops', () => {
		expect(coverageBlocks([trip(7, { journeys: [5] })])[1].seen).toBe(1);
	});

	it('counts a cancelled trip that no journey ran as cancelled', () => {
		const blocks = coverageBlocks([trip(7, { journeys: [], cancelled: true })]);

		expect(blocks[1]).toMatchObject({ seen: 0, cancelled: 1 });
	});

	it('counts a cancelled trip that a journey ran as seen', () => {
		const blocks = coverageBlocks([trip(7, { cancelled: true })]);

		expect(blocks[1]).toMatchObject({ seen: 1, cancelled: 0 });
	});

	it('totals the day for a share of seen trips over those not cancelled', () => {
		const blocks = coverageBlocks([
			trip(7),
			trip(10, { journeys: [] }),
			trip(13, { journeys: [], cancelled: true })
		]);

		expect(dayShare(blocks)).toEqual({ scheduled: 3, seen: 1, cancelled: 1 });
	});

	it('refuses a scheduled trip outside the service date', () => {
		expect(() => coverageBlocks([trip(27)])).toThrow(/between 3 and 27/);
	});
});
