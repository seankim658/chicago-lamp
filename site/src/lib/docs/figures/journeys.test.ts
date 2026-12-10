import { describe, expect, it } from 'vitest';
import { fallAt, splitJourneys, type Ping } from './journeys.ts';

function ping(seconds: number, feet: number, changes: Partial<Ping> = {}): Ping {
	return { seconds, feet, route: '1', pattern: 'north', direction: 'Northbound', ...changes };
}

const SOUTH: Partial<Ping> = { pattern: 'south', direction: 'Southbound' };

function journeysOf(pings: Ping[]): number[] {
	return splitJourneys(pings).map((placed) => placed.journey);
}

describe('splitting a trip into journeys', () => {
	it('keeps steady pings along one pattern as one journey', () => {
		expect(journeysOf([ping(0, 100), ping(30, 600), ping(60, 1200)])).toEqual([0, 0, 0]);
	});

	it('starts a new journey when the route changes', () => {
		const placed = splitJourneys([ping(0, 100), ping(30, 600, { route: '2' })]);

		expect(placed[1]).toMatchObject({ journey: 1, reasons: ['route'] });
	});

	it('starts a new journey when more than 30 minutes pass between pings', () => {
		const placed = splitJourneys([ping(0, 100), ping(1801, 600)]);

		expect(placed[1]).toMatchObject({ journey: 1, reasons: ['wait'] });
	});

	it('keeps one journey across a wait of exactly 30 minutes', () => {
		expect(journeysOf([ping(0, 100), ping(1800, 600)])).toEqual([0, 0]);
	});

	it('starts a new journey when the bus falls more than 2,500 feet back', () => {
		const placed = splitJourneys([ping(0, 9000), ping(30, 6000), ping(60, 6500)]);

		expect(placed[1]).toMatchObject({ journey: 1, reasons: ['restart'] });
	});

	it('keeps one journey across a fall of exactly 2,500 feet', () => {
		expect(journeysOf([ping(0, 9000), ping(30, 6500), ping(60, 7000)])).toEqual([0, 0, 0]);
	});

	it('treats a fall the next ping undoes within 2 minutes as a GPS error', () => {
		const placed = splitJourneys([ping(0, 9000), ping(30, 6000), ping(150, 9000)]);

		expect(placed.map((item) => item.journey)).toEqual([0, 0, 0]);
		expect(placed[1]).toMatchObject({ glitch: true, behind: true });
	});

	it('starts a new journey when the next ping undoes the fall too late', () => {
		expect(journeysOf([ping(0, 9000), ping(30, 6000), ping(151, 9000)])).toEqual([0, 1, 1]);
	});

	it('starts a new journey when the next ping undoing the fall is on another pattern', () => {
		const pings = [ping(0, 9000), ping(30, 6000), ping(60, 9500, { pattern: 'detour' })];

		expect(journeysOf(pings)).toEqual([0, 1, 1]);
	});

	it('measures a fall from the last ping on the same pattern', () => {
		const pings = [ping(0, 9000), ping(30, 200, SOUTH), ping(60, 5000)];

		expect(fallAt(pings, 2)).toBe(4000);
	});

	it('starts a new journey when the bus moves onto a pattern going the other way', () => {
		const placed = splitJourneys([ping(0, 11800), ping(30, 100, SOUTH)]);

		expect(placed[1]).toMatchObject({ journey: 1, reasons: ['turn'] });
	});

	it('keeps one journey when the bus moves onto a pattern going the same way', () => {
		expect(journeysOf([ping(0, 5000), ping(30, 5600, { pattern: 'detour' })])).toEqual([0, 0]);
	});

	it('starts a new journey when the bus moves onto a pattern with no direction', () => {
		const placed = splitJourneys([ping(0, 5000), ping(30, 100, { pattern: 'x', direction: null })]);

		expect(placed[1]).toMatchObject({ journey: 1, reasons: ['unknown direction'] });
	});

	it('starts a new journey when the bus moves off a pattern with no direction', () => {
		const pings = [ping(0, 5000, { pattern: 'x', direction: null }), ping(30, 5600)];

		expect(splitJourneys(pings)[1]).toMatchObject({ journey: 1, reasons: ['unknown direction'] });
	});

	it('marks a ping behind the furthest point of its stretch, but not one level with it', () => {
		const placed = splitJourneys([ping(0, 1000), ping(30, 900), ping(60, 1000)]);

		expect(placed.map((item) => item.behind)).toEqual([false, true, false]);
	});

	it('measures how far behind from the start of the new journey', () => {
		const placed = splitJourneys([ping(0, 9000), ping(30, 200), ping(60, 800)]);

		expect(placed.map((item) => item.behind)).toEqual([false, false, false]);
	});

	it('refuses pings out of time order', () => {
		expect(() => splitJourneys([ping(30, 100), ping(30, 200)])).toThrow(/after the one before/);
	});
});
