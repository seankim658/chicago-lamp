/**
 * The rule the guide gives for timing a train's arrivals, applied to made-up
 * reports so the figure can show each outcome. The archive's own code is in
 * Python. This copy only draws the figure and never touches real data.
 */

export interface Report {
	/** Seconds after the first report. */
	readonly seconds: number;
	/** The station Train Tracker says the train is heading for. */
	readonly station: string;
}

export interface Arrival {
	readonly station: string;
	/** The report before the change of next station, and the one after it. */
	readonly before: number;
	readonly after: number;
	/** Null when the reports can't say when the train arrived. */
	readonly time: number | null;
	/** Whether this change came straight back from a flicker. */
	readonly flickered: boolean;
	/** Whether the run goes back over its stations at this change, so a new trip starts. */
	readonly beforeSplit: boolean;
}

export const MAX_GAP_SECONDS = 120;

/**
 * One arrival for each change of next station, at the station named before
 * it. When a change goes straight back to the station before, both changes
 * were a flicker: the first gives no arrival and the second gives one with no
 * time.
 */
export function arrivalsOf(reports: readonly Report[]): Arrival[] {
	const changes = changeIndices(reports);
	const cuts = new Set(repeatCuts(reports));
	const arrivals: Arrival[] = [];
	changes.forEach((index, position) => {
		if (goesStraightBack(reports, changes, position)) {
			return;
		}
		const flickered = position > 0 && goesStraightBack(reports, changes, position - 1);
		arrivals.push(arrivalAt(reports, index, flickered, cuts.has(index + 1)));
	});
	return arrivals;
}

function changeIndices(reports: readonly Report[]): number[] {
	const changes: number[] = [];
	for (let index = 0; index + 1 < reports.length; index += 1) {
		if (reports[index].station !== reports[index + 1].station) {
			changes.push(index);
		}
	}
	return changes;
}

function goesStraightBack(
	reports: readonly Report[],
	changes: readonly number[],
	position: number
): boolean {
	const index = changes[position];
	const next = changes[position + 1];
	return next === index + 1 && reports[index + 2].station === reports[index].station;
}

function arrivalAt(
	reports: readonly Report[],
	index: number,
	flickered: boolean,
	beforeSplit: boolean
): Arrival {
	const gap = reports[index + 1].seconds - reports[index].seconds;
	const timed = gap <= MAX_GAP_SECONDS && !flickered && !beforeSplit;
	return {
		station: reports[index].station,
		before: index,
		after: index + 1,
		time: timed ? reports[index].seconds + Math.floor(gap / 2) : null,
		flickered,
		beforeSplit
	};
}

/**
 * The reports that start a new trip because the run names again a station it
 * left two or more stations before. Train Tracker can move a run number from
 * one train to another, so from there on it is a different train. A return to
 * the station named just before is a flicker, not a cut. Each new trip is
 * checked again from its own start.
 */
export function repeatCuts(reports: readonly Report[]): number[] {
	const cuts: number[] = [];
	let cut = firstRepeat(reports, 0);
	while (cut !== null) {
		cuts.push(cut);
		cut = firstRepeat(reports, cut);
	}
	return cuts;
}

/** The first report from the start of a trip that names again a station left two or more stations before. */
function firstRepeat(reports: readonly Report[], start: number): number | null {
	const visits: string[] = [];
	for (let index = start; index < reports.length; index += 1) {
		const station = reports[index].station;
		if (index > start && station === reports[index - 1].station) {
			continue;
		}
		if (goesBack(visits, station)) {
			return index;
		}
		visits.push(station);
	}
	return null;
}

/** Whether a visit to the station, after these visits, returns to it past two or more other stations. */
function goesBack(visits: readonly string[], station: string): boolean {
	const last = visits.lastIndexOf(station);
	if (last === -1 || visits.length - last <= 2) {
		return false;
	}
	const between = new Set(visits.slice(last + 1).filter((other) => other !== station));
	return between.size >= 2;
}
