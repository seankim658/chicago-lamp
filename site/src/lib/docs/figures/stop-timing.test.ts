import { describe, expect, it } from 'vitest';
import { clock, timeStop, type Ping } from './stop-timing.ts';

const STOP = 600;

function pings(...pairs: [number, number][]): Ping[] {
	return pairs.map(([seconds, feet]) => ({ seconds, feet }));
}

describe('timing a bus at a stop', () => {
	it('sees the bus at the stop when two pings fall within 100 feet', () => {
		const result = timeStop(
			pings([0, 120], [30, 380], [60, 540], [90, 560], [120, 650], [150, 900]),
			STOP
		);

		expect(result).toEqual({ method: 'observed', arrival: 60, departure: 120, used: [2, 3, 4] });
	});

	it('works the time out between pings when only one falls near the stop', () => {
		const result = timeStop(pings([0, 400], [30, 520], [60, 800]), STOP);

		expect(result.method).toBe('interpolated');
	});

	it('works the time out in proportion to distance', () => {
		const result = timeStop(pings([0, 150], [30, 420], [60, 760], [90, 1050]), STOP);

		expect(result).toEqual({ method: 'interpolated', time: 30 + (30 * 180) / 340, used: [1, 2] });
	});

	it('leaves the time null when the pings either side are over 2 minutes apart', () => {
		const result = timeStop(pings([0, 150], [30, 420], [180, 1100]), STOP);

		expect(result).toEqual({ method: null, reason: 'gap', between: [1, 2] });
	});

	it('times the stop when the pings either side are exactly 2 minutes apart', () => {
		const result = timeStop(pings([0, 450], [120, 750]), STOP);

		expect(result.method).toBe('interpolated');
	});

	it('leaves the time null when the bus would have gone faster than 60 miles an hour', () => {
		const result = timeStop(pings([0, 100], [10, 1100]), STOP);

		expect(result).toEqual({ method: null, reason: 'speed', between: [0, 1] });
	});

	it('leaves the time null when no ping comes before the stop', () => {
		const result = timeStop(pings([0, 750], [30, 900]), STOP);

		expect(result).toEqual({ method: null, reason: 'no ping before', between: null });
	});

	it('refuses pings that never reach the stop', () => {
		expect(() => timeStop(pings([0, 100], [30, 300]), STOP)).toThrow(/never passed it/);
	});
});

describe('the clock', () => {
	it('writes seconds as minutes and two-digit seconds', () => {
		expect(clock(0)).toBe('0:00');
		expect(clock(45.88)).toBe('0:46');
		expect(clock(150)).toBe('2:30');
	});
});
