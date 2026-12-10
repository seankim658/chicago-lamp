/**
 * The rule the guide gives for timing a bus at one stop, applied to made-up
 * pings so the figure can show each outcome. The archive's own code is in
 * Python. This copy only draws the figure and never touches real data.
 */

export interface Ping {
	/** Seconds after the first ping. */
	readonly seconds: number;
	/** Feet along the pattern. */
	readonly feet: number;
}

export type StopTime =
	| {
			readonly method: 'observed';
			readonly arrival: number;
			readonly departure: number;
			readonly used: readonly number[];
	  }
	| {
			readonly method: 'interpolated';
			readonly time: number;
			readonly used: readonly [number, number];
	  }
	| {
			readonly method: null;
			readonly reason: 'gap' | 'speed' | 'no ping before';
			readonly between: readonly [number, number] | null;
	  };

export const NEAR_FEET = 100;
export const MAX_GAP_SECONDS = 120;
/** 60 miles an hour, in feet a second. */
export const MAX_FEET_PER_SECOND = 88;

export function timeStop(pings: readonly Ping[], stopFeet: number): StopTime {
	const near = indicesNear(pings, stopFeet);
	if (near.length >= 2) {
		return {
			method: 'observed',
			arrival: pings[near[0]].seconds,
			departure: pings[near[near.length - 1]].seconds,
			used: near
		};
	}
	return timeBetweenPings(pings, stopFeet);
}

function indicesNear(pings: readonly Ping[], stopFeet: number): number[] {
	const near: number[] = [];
	pings.forEach((ping, index) => {
		if (Math.abs(ping.feet - stopFeet) <= NEAR_FEET) {
			near.push(index);
		}
	});
	return near;
}

function timeBetweenPings(pings: readonly Ping[], stopFeet: number): StopTime {
	const after = pings.findIndex((ping) => ping.feet >= stopFeet);
	if (after === -1) {
		throw new RangeError(
			`no ping reaches the stop at ${stopFeet} feet, so the bus never passed it`
		);
	}
	if (after === 0) {
		return { method: null, reason: 'no ping before', between: null };
	}
	const before = after - 1;
	const from = pings[before];
	const to = pings[after];
	const seconds = to.seconds - from.seconds;
	if (seconds > MAX_GAP_SECONDS) {
		return { method: null, reason: 'gap', between: [before, after] };
	}
	if ((to.feet - from.feet) / seconds > MAX_FEET_PER_SECOND) {
		return { method: null, reason: 'speed', between: [before, after] };
	}
	const share = (stopFeet - from.feet) / (to.feet - from.feet);
	return { method: 'interpolated', time: from.seconds + share * seconds, used: [before, after] };
}

/** A count of seconds as minutes and seconds, such as 1:05. */
export function clock(seconds: number): string {
	const whole = Math.round(seconds);
	const minutes = Math.floor(whole / 60);
	const rest = whole % 60;
	return `${minutes}:${String(rest).padStart(2, '0')}`;
}
