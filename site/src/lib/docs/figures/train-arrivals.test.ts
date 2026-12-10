import { describe, expect, it } from 'vitest';
import { arrivalsOf, type Report } from './train-arrivals.ts';

function reports(...pairs: [number, string][]): Report[] {
	return pairs.map(([seconds, station]) => ({ seconds, station }));
}

describe("timing a train's arrivals", () => {
	it('gives an arrival at the station named before each change, halfway between the reports', () => {
		const arrivals = arrivalsOf(reports([0, 'B'], [62, 'B'], [89, 'C'], [150, 'C'], [178, 'D']));

		expect(arrivals.map((arrival) => [arrival.station, arrival.time])).toEqual([
			['B', 62 + 13],
			['C', 164]
		]);
	});

	it('gives no arrival for the last station a train names', () => {
		expect(arrivalsOf(reports([0, 'B'], [30, 'B']))).toEqual([]);
	});

	it('leaves the time null when the reports either side are over 2 minutes apart', () => {
		const [arrival] = arrivalsOf(reports([0, 'B'], [30, 'B'], [165, 'C']));

		expect(arrival).toMatchObject({ station: 'B', time: null, flickered: false });
	});

	it('times the arrival when the reports either side are exactly 2 minutes apart', () => {
		const [arrival] = arrivalsOf(reports([0, 'B'], [120, 'C']));

		expect(arrival.time).toBe(60);
	});

	it('keeps the station a train flickered to with no time, and times the station before from the change that leaves it', () => {
		const arrivals = arrivalsOf(
			reports([0, 'B'], [30, 'B'], [59, 'C'], [88, 'B'], [118, 'B'], [147, 'C'])
		);

		expect(arrivals.map((arrival) => [arrival.station, arrival.time, arrival.flickered])).toEqual([
			['C', null, true],
			['B', 118 + 14, false]
		]);
	});
});
