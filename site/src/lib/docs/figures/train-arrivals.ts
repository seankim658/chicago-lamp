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
	const arrivals: Arrival[] = [];
	changes.forEach((index, position) => {
		if (goesStraightBack(reports, changes, position)) {
			return;
		}
		const flickered = position > 0 && goesStraightBack(reports, changes, position - 1);
		arrivals.push(arrivalAt(reports, index, flickered));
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

function arrivalAt(reports: readonly Report[], index: number, flickered: boolean): Arrival {
	const gap = reports[index + 1].seconds - reports[index].seconds;
	const timed = gap <= MAX_GAP_SECONDS && !flickered;
	return {
		station: reports[index].station,
		before: index,
		after: index + 1,
		time: timed ? reports[index].seconds + Math.floor(gap / 2) : null,
		flickered
	};
}
