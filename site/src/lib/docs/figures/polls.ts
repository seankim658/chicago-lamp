/**
 * The rules the guide gives for when polls run, applied to made-up calls so
 * the poll-clock figure can show each case. The archive's own code is in
 * Python. This copy only draws the figure and never touches real data.
 */

export const POLL_SECONDS = 30;
/** How long after its poll's time a retry may still start. */
export const RETRY_WINDOW_SECONDS = 20;

export type Outcome = 'ok' | 'Timeout';

export interface Call {
	/** Which of the poll's calls this is, and so which row it's drawn on. */
	readonly row: number;
	readonly asked: number;
	readonly answered: number;
	readonly outcome: Outcome;
	/** Whether this attempt retries the call on its row. */
	readonly retry: boolean;
}

export interface Poll {
	readonly time: number;
	/** Empty for a poll that was skipped. */
	readonly calls: readonly Call[];
}

/**
 * The polls a run of calls makes, from the poll times asked for. A poll whose
 * time comes before the last answer of the poll that ran before it is skipped.
 */
export function pollsOf(times: readonly number[], callsAt: (time: number) => Call[]): Poll[] {
	const polls: Poll[] = [];
	let busyUntil = -Infinity;
	for (const time of times) {
		if (time < busyUntil) {
			polls.push({ time, calls: [] });
			continue;
		}
		const calls = callsAt(time);
		checkRetries(time, calls);
		busyUntil = Math.max(...calls.map((call) => call.answered));
		polls.push({ time, calls });
	}
	return polls;
}

function checkRetries(time: number, calls: readonly Call[]): void {
	for (const call of calls) {
		if (call.retry && call.asked > time + RETRY_WINDOW_SECONDS) {
			throw new RangeError(
				`a retry may start at most ${RETRY_WINDOW_SECONDS} seconds after its poll, but the retry of call ${call.row} at the ${time} second poll starts at ${call.asked}`
			);
		}
	}
}

/** What the coverage log holds for a poll, in words. */
export function coverageOf(poll: Poll): string {
	if (poll.calls.length === 0) {
		return 'Skipped, so no rows';
	}
	const firstTries = poll.calls.filter((call) => !call.retry);
	const ok = firstTries.filter((call) => call.outcome === 'ok').length;
	const failed = firstTries.filter((call) => call.outcome !== 'ok');
	if (failed.length === 0) {
		return `${ok} ok`;
	}
	const retried = failed.map((call) => retryOf(poll, call.row));
	const parts = failed.map((call, index) =>
		retried[index]?.outcome === 'ok' ? `1 ${call.outcome} then ok on retry` : `1 ${call.outcome}`
	);
	return `${ok} ok, ${parts.join(', ')}`;
}

function retryOf(poll: Poll, row: number): Call | undefined {
	return poll.calls.find((call) => call.retry && call.row === row);
}

export function lastAnswer(poll: Poll): number {
	return Math.max(...poll.calls.map((call) => call.answered));
}
