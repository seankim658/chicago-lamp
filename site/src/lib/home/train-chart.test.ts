import { describe, expect, it } from 'vitest';
import {
	bunchAfterWait,
	chartTitle,
	clockSpan,
	firstPick,
	hourLabel,
	knownArrivals,
	parseTrainChart,
	pickableStations,
	trainBeforeWait,
	trainPath,
	trainsAt,
	waitMinutes,
	type ChartTrain,
	type TrainChart
} from './train-chart.ts';

const NAMES = [
	'Morse',
	'Loyola',
	'Wilson',
	'Belmont',
	'Clark/Division',
	'Lake',
	'Roosevelt',
	'47th',
	'69th',
	'87th'
];
const ROOSEVELT = 6;
const MINUTE = 60;

/** A train that takes a minute between stations, `wait` minutes behind the one before. */
function train(start: number, wait: number | null): ChartTrain {
	return {
		arrivals: NAMES.map((_name, index) => (start + index) * MINUTE),
		waits: NAMES.map(() => (wait === null ? null : wait * MINUTE))
	};
}

function chartOf(trains: ChartTrain[]): TrainChart {
	return {
		serviceDate: '2026-12-23',
		startHour: 16,
		endHour: 21,
		line: { name: 'Red', color: '#C60C30', toward: '95th' },
		stations: NAMES.map((name, index) => ({ name, seconds: index * MINUTE })),
		trains
	};
}

const CHART = chartOf([
	train(0, null),
	train(10, 10),
	train(35, 25),
	train(37, 2),
	train(40, 3),
	train(42, 2),
	train(50, 8)
]);

describe('parseTrainChart', () => {
	it('accepts a chart the build made', () => {
		expect(parseTrainChart(JSON.parse(JSON.stringify(CHART)))).toEqual(CHART);
	});

	it.each([
		['nothing', null],
		['a date that is not a date', { ...CHART, serviceDate: 'today' }],
		['hours that run backwards', { ...CHART, endHour: 15 }],
		['a colour that is not a hex colour', { ...CHART, line: { ...CHART.line, color: 'red' } }],
		['a station without a place', { ...CHART, stations: [{ name: 'Morse' }] }],
		['trains that are not a list', { ...CHART, trains: 'none' }],
		['no trains', { ...CHART, trains: [] }],
		['a train with too few stations', { ...CHART, trains: [{ arrivals: [0], waits: [0] }] }],
		['a day without a single known wait', { ...CHART, trains: [train(0, null)] }]
	])('refuses %s', (_name, value) => {
		expect(parseTrainChart(value)).toBeNull();
	});

	it('refuses a chart without a station a reader can pick', () => {
		const stations = CHART.stations.map(({ name, seconds }) => ({
			name: name === 'Lake' ? 'Pond' : name,
			seconds
		}));

		expect(parseTrainChart({ ...CHART, stations })).toBeNull();
	});
});

describe('trainsAt', () => {
	it('finds the longest and shortest waits', () => {
		const { longest, shortest } = trainsAt(CHART, 0);

		expect(longest).toEqual({ from: 10 * MINUTE, to: 35 * MINUTE });
		expect(waitMinutes(shortest)).toBe(2);
	});

	it('leaves out a wait the file does not give, however far apart the trains are', () => {
		const chart = chartOf([train(0, null), train(5, 5), train(60, null)]);

		expect(waitMinutes(trainsAt(chart, 0).longest)).toBe(5);
	});

	it('leaves out a wait that began before the chart', () => {
		const chart = chartOf([train(5, 30), train(9, 4)]);

		expect(waitMinutes(trainsAt(chart, 0).longest)).toBe(4);
	});

	it('leaves out trains without a time there, and those outside the hours shown', () => {
		const untimed = { ...train(20, null), arrivals: NAMES.map(() => null) };
		const chart = chartOf([train(-3, null), train(7, 7), untimed, train(301, null)]);

		expect(trainsAt(chart, 0).arrivals).toEqual([7 * MINUTE]);
	});
});

it('picks out the train that ran just before the long wait', () => {
	expect(trainBeforeWait(CHART)).toBe(CHART.trains[1]);
});

it('counts the trains that follow the long wait from the one that ends it', () => {
	const { station, arrivals } = bunchAfterWait(CHART);

	expect(CHART.stations[station].name).toBe('69th');
	expect(arrivals.map((time) => time / MINUTE - station)).toEqual([35, 37, 40, 42]);
});

it('starts at a station that can be picked', () => {
	expect(firstPick(CHART)).toBe(ROOSEVELT);
	expect(pickableStations(CHART)).toContain(ROOSEVELT);
});

it('draws a train straight past a station without a time', () => {
	const gap = { ...CHART.trains[0], arrivals: [0, null, 90, ...Array(7).fill(null)] };

	expect(trainPath(CHART, gap)).toBe('M0 0L90 120');
	expect(knownArrivals(gap)).toEqual([0, 90]);
});

describe('times', () => {
	it('writes a span across the hour', () => {
		expect(clockSpan(CHART, 7799, 11290)).toBe('6:09 to 7:08 p.m.');
	});

	it.each([
		[0, '12 a.m.'],
		[9, '9 a.m.'],
		[12, '12 p.m.'],
		[21, '9 p.m.'],
		[24, '12 a.m.']
	])('writes hour %i as %s', (hour, label) => {
		expect(hourLabel(hour)).toBe(label);
	});

	it('names the line, direction, date and hours in the title', () => {
		expect(chartTitle(CHART)).toBe('Red Line trains toward 95th on 23 December 2026, 4 to 9 p.m.');
	});
});
