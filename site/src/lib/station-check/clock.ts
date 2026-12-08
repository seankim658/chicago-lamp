/**
 * The offset between the phone's clock and the website's, read from the HTTP Date header.
 *
 * The header gives whole seconds, so one response only says the site's clock
 * was somewhere in a one-second span while the request was in flight. Each
 * response narrows the range of offsets that fit every response so far. Each
 * request after the first is timed to reach the site just as its clock would
 * tick over if the offset were the middle of that range, so whichever second
 * comes back halves the range, down to about one round trip. The offset is
 * the middle of what is left.
 *
 * The page measures on load and every minute while it is online, and keeps
 * the last offset that worked, since a platform may have no signal.
 */

export interface ClockCheck {
	/** Milliseconds to add to the phone's clock to match the website's. */
	readonly offsetMs: number;
	/** When the offset was measured, by the corrected clock. */
	readonly checkedUtcMs: number;
}

export interface ClockSource {
	now(): number;
	/** Return the website's Date header in milliseconds, or null when it can't be read. */
	probe(): Promise<number | null>;
	wait(ms: number): Promise<void>;
	isOnline(): boolean;
}

interface Sample {
	readonly sentMs: number;
	readonly receivedMs: number;
	readonly serverMs: number;
}

/** The smallest and largest offsets that fit every sample so far. */
interface Range {
	readonly lowest: number;
	readonly highest: number;
}

const SECOND_MS = 1000;
const MAX_SAMPLES = 8;
// Measuring stops early once the offset is known this closely.
const GOAL_WIDTH_MS = 150;
// A wider range than this, from a slow network, would mislead more than it helps.
const MAX_WIDTH_MS = 1000;
const REMEASURE_MS = 60_000;
const PROBE_TIMEOUT_MS = 5000;
// A HEAD request for the home page is small and always exists.
const PROBE_URL = '/';

/** Return the phone's time corrected by `check`, in milliseconds since 1970-01-01 UTC. */
export function correctedTime(check: ClockCheck, localMs: number): number {
	return localMs + check.offsetMs;
}

/**
 * Measure the offset, or return null when the site can't be reached, its
 * responses disagree, or the network is too slow to measure it closely.
 */
export async function measureClock(source: ClockSource): Promise<ClockCheck | null> {
	let range: Range = { lowest: -Infinity, highest: Infinity };
	let last: Sample | null = null;
	for (let count = 0; count < MAX_SAMPLES; count += 1) {
		if (last !== null) {
			await source.wait(delayToNextTick(range, last, source.now()));
		}
		last = await takeSample(source);
		if (last === null) {
			return null;
		}
		range = narrowed(range, last);
		if (range.lowest > range.highest) {
			return null;
		}
		if (range.highest - range.lowest <= GOAL_WIDTH_MS) {
			break;
		}
	}
	if (last === null || range.highest - range.lowest > MAX_WIDTH_MS) {
		return null;
	}
	const offsetMs = Math.round((range.lowest + range.highest) / 2);
	return { offsetMs, checkedUtcMs: last.receivedMs + offsetMs };
}

async function takeSample(source: ClockSource): Promise<Sample | null> {
	const sentMs = source.now();
	const serverMs = await source.probe();
	const receivedMs = source.now();
	return serverMs === null ? null : { sentMs, receivedMs, serverMs };
}

/** Keep the offsets that fit `sample` too, since the site read its clock between sending and receiving. */
function narrowed(range: Range, sample: Sample): Range {
	return {
		lowest: Math.max(range.lowest, sample.serverMs - sample.receivedMs),
		highest: Math.min(range.highest, sample.serverMs + SECOND_MS - sample.sentMs)
	};
}

/** Return how long to wait so the next request reaches the site when its clock ticks, by the range's middle. */
function delayToNextTick(range: Range, last: Sample, nowMs: number): number {
	const middle = (range.lowest + range.highest) / 2;
	const halfTrip = (last.receivedMs - last.sentMs) / 2;
	const tick = Math.ceil((nowMs + halfTrip + middle) / SECOND_MS) * SECOND_MS;
	return tick - middle - halfTrip - nowMs;
}

/**
 * Keep the offset measured, on start and every minute while online, and pass
 * each new measurement to `onCheck`. A failed measurement leaves the last one standing.
 */
export class ClockWatch {
	readonly #source: ClockSource;
	readonly #onCheck: (check: ClockCheck) => void;
	#timer: ReturnType<typeof setInterval> | null = null;
	#measuring = false;

	constructor(source: ClockSource, onCheck: (check: ClockCheck) => void) {
		this.#source = source;
		this.#onCheck = onCheck;
	}

	start(): void {
		if (this.#timer !== null) {
			return;
		}
		this.#timer = setInterval(() => void this.measure(), REMEASURE_MS);
		void this.measure();
	}

	stop(): void {
		if (this.#timer !== null) {
			clearInterval(this.#timer);
			this.#timer = null;
		}
	}

	/** Measure now, unless offline or already measuring, such as when the phone comes back online. */
	async measure(): Promise<void> {
		if (this.#measuring || !this.#source.isOnline()) {
			return;
		}
		this.#measuring = true;
		try {
			const check = await measureClock(this.#source);
			if (check !== null) {
				this.#onCheck(check);
			}
		} finally {
			this.#measuring = false;
		}
	}
}

/** Return the clock source of the browser the page runs in. */
export function browserClockSource(): ClockSource {
	return {
		now: () => Date.now(),
		probe: () => readServerTime(fetch),
		wait: (ms) => new Promise((done) => setTimeout(done, ms)),
		isOnline: () => navigator.onLine
	};
}

/**
 * Return the website's Date header in milliseconds, or null when it can't be read.
 *
 * The request skips every cache, the page's service worker included, since a
 * stored response carries the date it was first served.
 */
export async function readServerTime(fetchPage: typeof fetch): Promise<number | null> {
	let response: Response;
	try {
		response = await fetchPage(PROBE_URL, {
			method: 'HEAD',
			cache: 'no-store',
			signal: AbortSignal.timeout(PROBE_TIMEOUT_MS)
		});
	} catch {
		// No signal or a timeout. The caller keeps its last measurement.
		return null;
	}
	const header = response.headers.get('date');
	const serverMs = header === null ? NaN : Date.parse(header);
	return Number.isFinite(serverMs) ? serverMs : null;
}
