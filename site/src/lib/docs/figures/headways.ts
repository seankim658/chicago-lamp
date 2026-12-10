/**
 * The rule the guide gives for a bus's headway at a stop, applied to made-up
 * buses so the figure can show each outcome. The archive's own code is in
 * Python. This copy only draws the figure and never touches real data.
 *
 * The archive bounds the time an untimed bus could have passed the stop by its
 * known times at the stops either side. This copy has one stop, so it uses the
 * bus's pings either side, which give a window that is never wider.
 */

import { timeStop, type Ping } from './stop-timing.ts';

export interface Bus {
	readonly name: string;
	readonly route: string;
	/** Null when the bus's pattern names no direction. */
	readonly direction: string | null;
	/** Whether the bus's trip is of the service date the headways are for. */
	readonly sameDate: boolean;
	/** Seconds are the time of day. */
	readonly pings: readonly Ping[];
}

export type NoHeadway =
	| 'no departure'
	| 'no direction'
	| 'first at the stop'
	| 'unseen bus between'
	| 'other service date between';

export interface HeadwayRow {
	readonly bus: string;
	/** Null when the pings can't say when the bus left the stop. */
	readonly departure: number | null;
	/** The earliest and latest the bus could have left the stop, which are the same once it has a time. */
	readonly window: readonly [number, number];
	/** When the bus before on the same route and direction left, or null when none did. */
	readonly previous: number | null;
	/** Seconds since the bus before left, or null for the reason given. */
	readonly headway: number | null;
	readonly reason: NoHeadway | null;
}

interface Passing {
	readonly bus: Bus;
	readonly departure: number | null;
	/** The earliest and latest the bus could have left the stop. */
	readonly window: readonly [number, number];
}

/** One row for each bus of the service date, in the order given. */
export function headwaysAt(buses: readonly Bus[], stopFeet: number): HeadwayRow[] {
	const passings = buses.filter((bus) => bus.sameDate).map((bus) => passingOf(bus, stopFeet));
	const previous = previousDepartures(passings);
	return passings.map((passing) => {
		const before = previous.get(passing) ?? null;
		const reason = noHeadway(passing, before, passings, buses);
		const headway =
			reason === null && before !== null && passing.departure !== null
				? passing.departure - before
				: null;
		return {
			bus: passing.bus.name,
			departure: passing.departure,
			window: passing.window,
			previous: before,
			headway,
			reason
		};
	});
}

function passingOf(bus: Bus, stopFeet: number): Passing {
	const result = timeStop(bus.pings, stopFeet);
	if (result.method === 'observed') {
		return { bus, departure: result.departure, window: [result.departure, result.departure] };
	}
	if (result.method === 'interpolated') {
		return { bus, departure: result.time, window: [result.time, result.time] };
	}
	if (result.between === null) {
		const first = bus.pings[0].seconds;
		return { bus, departure: null, window: [first, first] };
	}
	const [from, to] = result.between;
	return { bus, departure: null, window: [bus.pings[from].seconds, bus.pings[to].seconds] };
}

/** Each timed departure with a direction, mapped to the one before it on the same route and direction. */
function previousDepartures(passings: readonly Passing[]): Map<Passing, number> {
	const timed: { passing: Passing; departure: number }[] = [];
	for (const passing of passings) {
		if (passing.departure !== null && passing.bus.direction !== null) {
			timed.push({ passing, departure: passing.departure });
		}
	}
	timed.sort((a, b) => a.departure - b.departure);
	const previous = new Map<Passing, number>();
	const latest = new Map<string, number>();
	for (const { passing, departure } of timed) {
		const line = `${passing.bus.route} ${passing.bus.direction}`;
		const before = latest.get(line);
		if (before !== undefined) {
			previous.set(passing, before);
		}
		latest.set(line, departure);
	}
	return previous;
}

function noHeadway(
	passing: Passing,
	before: number | null,
	passings: readonly Passing[],
	buses: readonly Bus[]
): NoHeadway | null {
	if (passing.departure === null) {
		return 'no departure';
	}
	if (passing.bus.direction === null) {
		return 'no direction';
	}
	if (before === null) {
		return 'first at the stop';
	}
	const between: readonly [number, number] = [before, passing.departure];
	if (passings.some((other) => isUnseen(other, passing.bus) && overlaps(other.window, between))) {
		return 'unseen bus between';
	}
	if (
		buses.some(
			(bus) => !bus.sameDate && sameLine(bus, passing.bus) && overlaps(inService(bus), between)
		)
	) {
		return 'other service date between';
	}
	return null;
}

/** A bus whose time or direction at the stop is unknown, so it may have left in this bus's direction unseen. */
function isUnseen(other: Passing, bus: Bus): boolean {
	const unknown = other.departure === null || other.bus.direction === null;
	const mayMatch = other.bus.direction === null || other.bus.direction === bus.direction;
	return unknown && mayMatch && sameLine(other.bus, bus);
}

function sameLine(a: Bus, b: Bus): boolean {
	return a.route === b.route;
}

function inService(bus: Bus): readonly [number, number] {
	return [bus.pings[0].seconds, bus.pings[bus.pings.length - 1].seconds];
}

function overlaps(a: readonly [number, number], b: readonly [number, number]): boolean {
	return a[0] <= b[1] && a[1] >= b[0];
}
