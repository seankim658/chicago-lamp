/**
 * The home page chart of the trains that ran on one line, in one direction, on one day.
 *
 * The build lists the trains from a published rail events file. Times are
 * seconds from the start of the chart, so a train that set out earlier has
 * negative ones, and null where the file gives none.
 */

export interface TrainChart {
	readonly serviceDate: string;
	readonly startHour: number;
	readonly endHour: number;
	readonly line: ChartLine;
	readonly stations: readonly ChartStation[];
	readonly trains: readonly ChartTrain[];
}

export interface ChartLine {
	readonly name: string;
	readonly color: string;
	/** Where the trains are heading. */
	readonly toward: string;
}

export interface ChartStation {
	readonly name: string;
	/** The usual running time from the chart's first station, which places this one down the chart. */
	readonly seconds: number;
}

/** One train's arrivals, and the wait before each, in the order of the chart's stations. */
export interface ChartTrain {
	readonly arrivals: readonly (number | null)[];
	readonly waits: readonly (number | null)[];
}

/** A stretch at a station with no train, ended by the arrival at `to`. */
export interface Wait {
	readonly from: number;
	readonly to: number;
}

/** What the chart marks at one station. */
export interface StationTrains {
	readonly arrivals: readonly number[];
	readonly longest: Wait;
	readonly shortest: Wait;
}

/** The stations a reader can pick. Naming all of them would leave no room to tap one. */
const PICKABLE = [
	'Morse',
	'Wilson',
	'Belmont',
	'Clark/Division',
	'Lake',
	'Roosevelt',
	'47th',
	'69th',
	'87th'
];

/** The station picked at first, where the day's long wait is plain to see. */
const FIRST_PICK = 'Roosevelt';
/** The station where the chart points out the trains that follow the long wait. */
const BUNCH_STATION = '69th';
const BUNCH_SIZE = 4;

const COLOR = /^#[0-9A-F]{6}$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

const longDate = new Intl.DateTimeFormat('en-GB', {
	day: 'numeric',
	month: 'long',
	year: 'numeric',
	timeZone: 'UTC'
});

/**
 * Return the chart in `value`, or null when it isn't one, so a bad file shows no chart.
 *
 * Every station a reader can pick must have a wait to show, since the chart
 * and its words are built round the longest one.
 */
export function parseTrainChart(value: unknown): TrainChart | null {
	if (!isTrainChart(value)) {
		return null;
	}
	const complete = PICKABLE.every((name) => {
		const station = stationIndex(value, name);
		return station !== -1 && waitsAt(value, station).length > 0;
	});
	return complete ? value : null;
}

/** Return the positions in `chart.stations` of the stations a reader can pick. */
export function pickableStations(chart: TrainChart): number[] {
	return PICKABLE.map((name) => stationIndex(chart, name));
}

export function firstPick(chart: TrainChart): number {
	return stationIndex(chart, FIRST_PICK);
}

/** Return the chart's length across, in seconds. */
export function chartSeconds(chart: TrainChart): number {
	return (chart.endHour - chart.startHour) * 3600;
}

/** Return the arrivals within the chart at a station, and its longest and shortest waits. */
export function trainsAt(chart: TrainChart, station: number): StationTrains {
	const waits = waitsAt(chart, station);
	return {
		arrivals: arrivalsAt(chart, station),
		longest: waits.reduce((best, wait) => (length(wait) > length(best) ? wait : best)),
		shortest: waits.reduce((best, wait) => (length(wait) < length(best) ? wait : best))
	};
}

/** Return the train that reached the first picked station just before its longest wait. */
export function trainBeforeWait(chart: TrainChart): ChartTrain {
	const station = firstPick(chart);
	const { from } = trainsAt(chart, station).longest;
	const distance = (train: ChartTrain) => Math.abs((train.arrivals[station] ?? Infinity) - from);
	return chart.trains.reduce((best, train) => (distance(train) < distance(best) ? train : best));
}

/** Return the first trains to come after the long wait, and the station they are timed at. */
export function bunchAfterWait(chart: TrainChart): { station: number; arrivals: number[] } {
	const station = stationIndex(chart, BUNCH_STATION);
	const { arrivals, longest } = trainsAt(chart, station);
	return {
		station,
		arrivals: arrivals.filter((time) => time >= longest.to).slice(0, BUNCH_SIZE)
	};
}

/** Return the times a train has, leaving out the stations where it has none. */
export function knownArrivals(train: ChartTrain): number[] {
	return train.arrivals.filter((time) => time !== null);
}

/** Return a train's line as SVG path data, straight past any station without a time. */
export function trainPath(chart: TrainChart, train: ChartTrain): string {
	const points = train.arrivals.flatMap((time, station) =>
		time === null ? [] : [`${time} ${chart.stations[station].seconds}`]
	);
	return `M${points.join('L')}`;
}

export function wholeMinutes(seconds: number): number {
	return Math.round(seconds / 60);
}

/** Write a wait's length in whole minutes. */
export function waitMinutes(wait: Wait): number {
	return wholeMinutes(length(wait));
}

/** Write a time on the chart as a clock shows it, such as "6:09". */
export function clockTime(chart: TrainChart, seconds: number): string {
	const minutes = chart.startHour * 60 + Math.floor(seconds / 60);
	const pastHour = String(minutes % 60).padStart(2, '0');
	return `${clockHour(Math.floor(minutes / 60))}:${pastHour}`;
}

/** Write an hour of the day, such as "4 p.m.". */
export function hourLabel(hour: number): string {
	return `${clockHour(hour)} ${halfOfDay(hour)}`;
}

/** Write a span of clock times on the chart, such as "6:09 to 7:08 p.m.". */
export function clockSpan(chart: TrainChart, from: number, to: number): string {
	const lastHour = chart.startHour + Math.floor(to / 3600);
	return `${clockTime(chart, from)} to ${clockTime(chart, to)} ${halfOfDay(lastHour)}`;
}

/** Say what the chart shows, such as "Red Line trains toward 95th on 23 December 2026, 4 to 9 p.m.". */
export function chartTitle(chart: TrainChart): string {
	const { line, serviceDate, startHour, endHour } = chart;
	const date = longDate.format(Date.parse(`${serviceDate}T00:00:00Z`));
	const hours = `${clockHour(startHour)} to ${hourLabel(endHour)}`;
	return `${line.name} Line trains toward ${line.toward} on ${date}, ${hours}`;
}

function stationIndex(chart: TrainChart, name: string): number {
	return chart.stations.findIndex((station) => station.name === name);
}

function arrivalsAt(chart: TrainChart, station: number): number[] {
	const end = chartSeconds(chart);
	return chart.trains
		.map((train) => train.arrivals[station])
		.filter((time) => time !== null)
		.filter((time) => time >= 0 && time <= end)
		.sort((a, b) => a - b);
}

/**
 * Return the waits at a station that began and ended on the chart.
 *
 * A wait the file leaves null is left out, since a train may have come unseen.
 */
function waitsAt(chart: TrainChart, station: number): Wait[] {
	const end = chartSeconds(chart);
	return chart.trains.flatMap((train) => {
		const to = train.arrivals[station];
		const wait = train.waits[station];
		if (to === null || wait === null || to - wait < 0 || to > end) {
			return [];
		}
		return [{ from: to - wait, to }];
	});
}

function length(wait: Wait): number {
	return wait.to - wait.from;
}

function clockHour(hour: number): number {
	return hour % 12 === 0 ? 12 : hour % 12;
}

function halfOfDay(hour: number): string {
	return hour % 24 < 12 ? 'a.m.' : 'p.m.';
}

function isTrainChart(value: unknown): value is TrainChart {
	if (!isRecord(value)) {
		return false;
	}
	const { serviceDate, startHour, endHour, line, stations, trains } = value;
	return (
		typeof serviceDate === 'string' &&
		DATE.test(serviceDate) &&
		Number.isInteger(startHour) &&
		Number.isInteger(endHour) &&
		Number(startHour) < Number(endHour) &&
		isChartLine(line) &&
		Array.isArray(stations) &&
		stations.every(isChartStation) &&
		Array.isArray(trains) &&
		trains.every((train) => isChartTrain(train, stations.length))
	);
}

function isChartLine(value: unknown): value is ChartLine {
	return (
		isRecord(value) &&
		typeof value.name === 'string' &&
		typeof value.toward === 'string' &&
		typeof value.color === 'string' &&
		COLOR.test(value.color)
	);
}

function isChartStation(value: unknown): value is ChartStation {
	return isRecord(value) && typeof value.name === 'string' && Number.isInteger(value.seconds);
}

function isChartTrain(value: unknown, stationCount: number): value is ChartTrain {
	return (
		isRecord(value) &&
		isTimeList(value.arrivals, stationCount) &&
		isTimeList(value.waits, stationCount)
	);
}

function isTimeList(value: unknown, stationCount: number): boolean {
	return (
		Array.isArray(value) &&
		value.length === stationCount &&
		value.every((time) => time === null || Number.isInteger(time))
	);
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === 'object' && value !== null;
}
