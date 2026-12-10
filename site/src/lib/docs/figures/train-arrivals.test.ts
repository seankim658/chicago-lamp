import { describe, expect, it } from 'vitest';
import { arrivalsOf, repeatCuts, type Report } from './train-arrivals.ts';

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

describe('cutting a run where it seems to go back', () => {
	it('cuts where the run names again a station it left two stations before', () => {
		const run = reports([0, 'B'], [30, 'C'], [60, 'D'], [90, 'B']);

		expect(repeatCuts(run)).toEqual([3]);
	});

	it('leaves a return to the station named just before as a flicker, not a cut', () => {
		expect(repeatCuts(reports([0, 'B'], [30, 'C'], [60, 'B']))).toEqual([]);
	});

	it('leaves a return one station back as a flicker, then cuts at the return past two', () => {
		const run = reports([0, 'B'], [30, 'C'], [60, 'D'], [90, 'C'], [120, 'B']);

		expect(repeatCuts(run)).toEqual([4]);
	});

	it('checks the new trip from its own start after each cut', () => {
		const run = reports(
			[0, 'B'],
			[30, 'C'],
			[60, 'D'],
			[90, 'B'],
			[120, 'C'],
			[150, 'D'],
			[180, 'B']
		);

		expect(repeatCuts(run)).toEqual([3, 6]);
	});

	it('gives the arrival just before a cut no time', () => {
		const arrivals = arrivalsOf(
			reports([0, 'B'], [30, 'B'], [60, 'C'], [90, 'C'], [120, 'D'], [150, 'D'], [175, 'B'])
		);

		expect(arrivals.map((arrival) => [arrival.station, arrival.time, arrival.beforeSplit])).toEqual(
			[
				['B', 45, false],
				['C', 105, false],
				['D', null, true]
			]
		);
	});
});
