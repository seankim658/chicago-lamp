import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	ClockWatch,
	correctedTime,
	measureClock,
	readServerTime,
	type ClockCheck,
	type ClockSource
} from './clock.ts';

/** A phone and a website whose clocks differ by `offsetMs`, joined by a network taking `roundTripMs`. */
class FakeNetwork implements ClockSource {
	localMs = 1_796_742_000_250;
	probes = 0;
	online = true;
	serverJumpMs = 0;
	reachable = true;

	constructor(
		readonly offsetMs: number,
		readonly roundTripMs: number
	) {}

	now(): number {
		return this.localMs;
	}

	async probe(): Promise<number | null> {
		this.probes += 1;
		this.localMs += this.roundTripMs / 2;
		const serverMs = this.localMs + this.offsetMs + this.serverJumpMs * (this.probes - 1);
		this.localMs += this.roundTripMs / 2;
		return this.reachable ? Math.floor(serverMs / 1000) * 1000 : null;
	}

	async wait(ms: number): Promise<void> {
		this.localMs += ms;
	}

	isOnline(): boolean {
		return this.online;
	}
}

describe('measureClock', () => {
	it.each([
		['a phone behind the site', 2345],
		['a phone ahead of the site', -61_870],
		['a phone in step with the site', 0]
	])('finds the offset of %s to within a tenth of a second', async (_name, offsetMs) => {
		const check = await measureClock(new FakeNetwork(offsetMs, 40));

		expect(check).not.toBeNull();
		expect(Math.abs(check!.offsetMs - offsetMs)).toBeLessThanOrEqual(100);
	});

	it('stamps the check with the corrected time it finished', async () => {
		const network = new FakeNetwork(2345, 40);

		const check = await measureClock(network);

		expect(check!.checkedUtcMs).toBe(network.localMs + check!.offsetMs);
	});

	it('stops sampling once the offset is known closely', async () => {
		const network = new FakeNetwork(2345, 40);

		await measureClock(network);

		expect(network.probes).toBeLessThanOrEqual(5);
	});

	it('gives up when the site cannot be reached', async () => {
		const network = new FakeNetwork(2345, 40);
		network.reachable = false;

		expect(await measureClock(network)).toBeNull();
	});

	it('gives up when the network is too slow to measure closely', async () => {
		expect(await measureClock(new FakeNetwork(2345, 1500))).toBeNull();
	});

	it('gives up when the site’s answers disagree', async () => {
		const network = new FakeNetwork(2345, 40);
		network.serverJumpMs = -3000;

		expect(await measureClock(network)).toBeNull();
	});
});

describe('correctedTime', () => {
	it('adds the offset to the phone’s time', () => {
		expect(correctedTime({ offsetMs: -1250, checkedUtcMs: 0 }, 1_796_742_245_000)).toBe(
			1_796_742_243_750
		);
	});
});

describe('ClockWatch', () => {
	afterEach(() => {
		vi.useRealTimers();
	});

	function watch(network: FakeNetwork): { checks: ClockCheck[]; clock: ClockWatch } {
		const checks: ClockCheck[] = [];
		return { checks, clock: new ClockWatch(network, (check) => checks.push(check)) };
	}

	it('measures on start and again every minute', async () => {
		vi.useFakeTimers();
		const { checks, clock } = watch(new FakeNetwork(2345, 40));

		clock.start();
		await vi.advanceTimersByTimeAsync(0);
		expect(checks).toHaveLength(1);

		await vi.advanceTimersByTimeAsync(60_000);
		expect(checks).toHaveLength(2);
		clock.stop();
	});

	it('stops measuring once stopped', async () => {
		vi.useFakeTimers();
		const { checks, clock } = watch(new FakeNetwork(2345, 40));

		clock.start();
		await vi.advanceTimersByTimeAsync(0);
		clock.stop();
		await vi.advanceTimersByTimeAsync(120_000);

		expect(checks).toHaveLength(1);
	});

	it('does not try while the phone is offline', async () => {
		const network = new FakeNetwork(2345, 40);
		network.online = false;
		const { checks, clock } = watch(network);

		await clock.measure();

		expect(network.probes).toBe(0);
		expect(checks).toEqual([]);
	});

	it('passes on nothing when a measurement fails', async () => {
		const network = new FakeNetwork(2345, 40);
		network.reachable = false;
		const { checks, clock } = watch(network);

		await clock.measure();

		expect(checks).toEqual([]);
	});

	it('does not start a second measurement while one is under way', async () => {
		const network = new FakeNetwork(2345, 40);
		const { checks, clock } = watch(network);

		await Promise.all([clock.measure(), clock.measure()]);

		expect(checks).toHaveLength(1);
	});
});

describe('readServerTime', () => {
	function respond(headers: Record<string, string>): typeof fetch {
		return vi.fn(async () => new Response(null, { headers }));
	}

	it('reads the Date header', async () => {
		const fetchPage = respond({ date: 'Tue, 08 Dec 2026 06:30:15 GMT' });

		expect(await readServerTime(fetchPage)).toBe(Date.UTC(2026, 11, 8, 6, 30, 15));
	});

	it('asks for the headers alone, past every cache', async () => {
		const fetchPage = respond({ date: 'Tue, 08 Dec 2026 06:30:15 GMT' });

		await readServerTime(fetchPage);

		expect(fetchPage).toHaveBeenCalledWith(
			'/',
			expect.objectContaining({ method: 'HEAD', cache: 'no-store' })
		);
	});

	it.each([
		['no Date header', {}],
		['a Date header that is not a date', { date: 'soon' }]
	])('returns null for %s', async (_name, headers) => {
		expect(await readServerTime(respond(headers))).toBeNull();
	});

	it('returns null when the request fails', async () => {
		const fetchPage = vi.fn(async () => {
			throw new TypeError('Failed to fetch');
		});

		expect(await readServerTime(fetchPage)).toBeNull();
	});
});
