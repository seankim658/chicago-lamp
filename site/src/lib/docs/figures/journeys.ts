/**
 * The rule the guide gives for splitting a bus trip into journeys, applied to
 * made-up pings so the figure can show each outcome. The archive's own code is
 * in Python. This copy only draws the figure and never touches real data.
 */

export interface Ping {
	/** Seconds after the first ping. */
	readonly seconds: number;
	/** Feet along the ping's pattern, which each pattern counts from its own start. */
	readonly feet: number;
	readonly route: string;
	readonly pattern: string;
	/** Null when the pattern names no direction. */
	readonly direction: string | null;
}

export type Reason = 'route' | 'wait' | 'restart' | 'turn' | 'unknown direction';

export interface PlacedPing {
	readonly ping: Ping;
	/** Counted from 0, in the order the trip's journeys began. */
	readonly journey: number;
	/** Why a new journey starts at this ping. Empty for every other ping. */
	readonly reasons: readonly Reason[];
	/** Whether this ping fell far enough to restart, but the next ping undid the fall. */
	readonly glitch: boolean;
	/** Whether the ping is behind the furthest point its stretch reached, so step 3 drops it. */
	readonly behind: boolean;
}

/** A wait longer than this between two pings means the bus left service. */
export const OUT_OF_SERVICE_SECONDS = 30 * 60;
/** A fall back along a pattern longer than this means the bus started it again. */
export const RESTART_FEET = 2500;
/** A bus back past where it fell from within this time never left, so its fall was a GPS error. */
export const GLITCH_SECONDS = 120;

export function splitJourneys(pings: readonly Ping[]): PlacedPing[] {
	checkOrder(pings);
	const placed: PlacedPing[] = [];
	let journey = -1;
	let stretchStart = 0;
	pings.forEach((ping, index) => {
		const cuts = cutsAt(pings, index);
		if (index === 0 || cuts.length > 0 || ping.pattern !== pings[index - 1].pattern) {
			stretchStart = index;
		}
		const reasons = cuts.length > 0 ? cuts : directionReasons(pings, index);
		if (index === 0 || reasons.length > 0) {
			journey += 1;
		}
		const glitch = fallsFarEnough(pings, index) && fallUndone(pings, index);
		const behind = isBehind(pings, stretchStart, index);
		placed.push({ ping, journey, reasons, glitch, behind });
	});
	return placed;
}

/**
 * How far the ping is behind the bus's last ping on the same pattern, or null
 * when no earlier ping is on that pattern.
 */
export function fallAt(pings: readonly Ping[], index: number): number | null {
	const ping = pings[index];
	for (let earlier = index - 1; earlier >= 0; earlier -= 1) {
		if (pings[earlier].pattern === ping.pattern) {
			return pings[earlier].feet - ping.feet;
		}
	}
	return null;
}

function checkOrder(pings: readonly Ping[]): void {
	pings.forEach((ping, index) => {
		if (index > 0 && ping.seconds <= pings[index - 1].seconds) {
			throw new RangeError(
				`each ping must come after the one before, but ping ${index} is at ${ping.seconds} s`
			);
		}
	});
}

/** The cuts that start a new journey whatever the patterns' directions. */
function cutsAt(pings: readonly Ping[], index: number): Reason[] {
	if (index === 0) {
		return [];
	}
	const ping = pings[index];
	const before = pings[index - 1];
	const cuts: Reason[] = [];
	if (ping.route !== before.route) {
		cuts.push('route');
	}
	if (ping.seconds - before.seconds > OUT_OF_SERVICE_SECONDS) {
		cuts.push('wait');
	}
	if (fallsFarEnough(pings, index) && !fallUndone(pings, index)) {
		cuts.push('restart');
	}
	return cuts;
}

/**
 * A move onto another pattern starts a new journey when it changes direction,
 * or when either pattern's direction is unknown, since two journeys must not
 * be joined without knowing they are one.
 */
function directionReasons(pings: readonly Ping[], index: number): Reason[] {
	if (index === 0 || pings[index].pattern === pings[index - 1].pattern) {
		return [];
	}
	const now = pings[index].direction;
	const before = pings[index - 1].direction;
	if (now === null || before === null) {
		return ['unknown direction'];
	}
	return now === before ? [] : ['turn'];
}

function fallsFarEnough(pings: readonly Ping[], index: number): boolean {
	const fall = fallAt(pings, index);
	return fall !== null && fall > RESTART_FEET;
}

/** Whether the next ping is back at or past where the fall began, on the same pattern, soon enough. */
function fallUndone(pings: readonly Ping[], index: number): boolean {
	const ping = pings[index];
	const next = pings[index + 1];
	const fall = fallAt(pings, index);
	if (next === undefined || fall === null || next.pattern !== ping.pattern) {
		return false;
	}
	return next.feet >= ping.feet + fall && next.seconds - ping.seconds <= GLITCH_SECONDS;
}

function isBehind(pings: readonly Ping[], stretchStart: number, index: number): boolean {
	let furthest = -Infinity;
	for (let earlier = stretchStart; earlier < index; earlier += 1) {
		furthest = Math.max(furthest, pings[earlier].feet);
	}
	return pings[index].feet < furthest;
}
