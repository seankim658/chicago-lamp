/**
 * The three made-up mornings the headway figure can show, one for each way a
 * headway is kept or left null, with what the figure says about each.
 */

import { headwaysAt, type Bus, type HeadwayRow, type NoHeadway } from './headways.ts';
import type { Ping } from './stop-timing.ts';

export const HEADWAY_STOP_FEET = 6000;
/** How long the chart's stretch of time is. */
export const HEADWAY_SPAN_SECONDS = 40 * 60;

export interface HeadwayExample {
	readonly id: 'seen' | 'unseen' | 'other';
	readonly label: string;
	/** The label on a phone, where three tabs share one row. */
	readonly shortLabel: string;
	/** The time of day the chart starts at, in seconds. */
	readonly start: number;
	readonly buses: readonly Bus[];
	readonly rows: readonly HeadwayRow[];
}

/** A bus that runs 12,000 feet in 10 minutes from the given time of day, pinging every 30 seconds. */
function bus(name: string, start: number, changes: Partial<Bus> = {}): Bus {
	const pings: Ping[] = [];
	for (let offset = 0; offset <= 600; offset += 30) {
		pings.push({ seconds: start + offset, feet: 20 * offset });
	}
	return { name, route: '1', direction: 'Northbound', sameDate: true, pings, ...changes };
}

/** The same bus with no pings strictly between two offsets from its start. */
function withGap(item: Bus, from: number, to: number): Bus {
	const start = item.pings[0].seconds;
	const pings = item.pings.filter(
		(ping) => ping.seconds - start <= from || ping.seconds - start >= to
	);
	return { ...item, pings };
}

function at(hours: number, minutes: number): number {
	return hours * 3600 + minutes * 60;
}

function example(
	id: HeadwayExample['id'],
	labels: [string, string],
	start: number,
	buses: Bus[]
): HeadwayExample {
	const rows = headwaysAt(buses, HEADWAY_STOP_FEET);
	return { id, label: labels[0], shortLabel: labels[1], start, buses, rows };
}

export const HEADWAY_EXAMPLES: readonly HeadwayExample[] = [
	example('seen', ['All seen', 'All seen'], at(8, 0), [
		bus('A', at(8, 1)),
		bus('B', at(8, 10)),
		bus('C', at(8, 22)),
		bus('D', at(8, 31))
	]),
	example('unseen', ['A bus unseen', 'Unseen'], at(8, 0), [
		bus('A', at(8, 1)),
		withGap(bus('B', at(8, 12)), 270, 420),
		bus('C', at(8, 22)),
		bus('D', at(8, 31))
	]),
	example('other', ["Another date's bus", 'Other date'], at(2, 35), [
		bus('A', at(2, 36)),
		bus('N', at(2, 47), { sameDate: false }),
		bus('C', at(2, 54)),
		bus('D', at(3, 3))
	])
];

/** A time of day as hours and minutes, such as 8:06. */
export function timeOfDay(seconds: number): string {
	const minutes = Math.round(seconds / 60);
	return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}`;
}

export function minutesText(seconds: number): string {
	return `${Math.round(seconds / 60)} min`;
}

/** Why a row has no headway, in the words the figure's table uses. */
export function reasonText(example: HeadwayExample, reason: NoHeadway): string {
	switch (reason) {
		case 'no departure':
			return 'No time at the stop';
		case 'no direction':
			return 'Its pattern has no direction';
		case 'first at the stop':
			return 'First at the stop';
		case 'unseen bus between':
			return `Bus ${unseenName(example)} could have left between, unseen`;
		case 'other service date between':
			return 'A bus of another service date was out';
	}
}

function unseenName(example: HeadwayExample): string {
	const untimed = example.rows.find((row) => row.departure === null);
	if (untimed === undefined) {
		throw new RangeError(`example ${example.id} has no bus without a time at the stop`);
	}
	return untimed.bus;
}

/** What the chart shows, in words, for a screen reader. */
export function describe(example: HeadwayExample): string {
	const sentences = example.rows.map((row) => {
		const left =
			row.departure === null
				? `Bus ${row.bus} has no time at the stop`
				: `Bus ${row.bus} leaves at ${timeOfDay(row.departure)}`;
		const headway =
			row.headway !== null
				? `${minutesText(row.headway)} after the bus before`
				: row.reason === null || row.reason === 'no departure'
					? null
					: `with no headway: ${lowerFirst(reasonText(example, row.reason))}`;
		return headway === null ? `${left}.` : `${left}, ${headway}.`;
	});
	const other = example.buses.find((bus) => !bus.sameDate);
	const note =
		other === undefined ? '' : ` Bus ${other.name} is on a trip of another service date.`;
	return sentences.join(' ') + note;
}

function lowerFirst(text: string): string {
	return text.charAt(0).toLowerCase() + text.slice(1);
}
