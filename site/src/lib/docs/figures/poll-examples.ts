/**
 * The three made-up runs of Bus Tracker polls the poll-clock figure can show:
 * a normal minute, a call that fails and is retried, and a poll slow enough
 * that the next one is skipped.
 */

import { clock } from './stop-timing.ts';
import {
	lastAnswer,
	POLL_SECONDS,
	pollsOf,
	RETRY_WINDOW_SECONDS,
	type Call,
	type Poll
} from './polls.ts';

export const CALLS_PER_POLL = 13;
export const POLL_TIMES: readonly number[] = [0, 1, 2, 3].map((index) => index * POLL_SECONDS);

/** How long each call of an ordinary poll takes to be answered, in seconds. */
const QUICK = [0.6, 0.8, 0.7, 1.1, 0.9, 0.6, 1.4, 0.8, 0.7, 1.0, 0.9, 0.6, 0.8];
const SLOW = [14, 19, 12, 22, 34, 17, 26, 15, 21, 18, 24, 16, 20];

export interface PollExample {
	readonly id: 'normal' | 'retry' | 'slow';
	readonly label: string;
	/** The label on a phone, where three tabs share one row. */
	readonly shortLabel: string;
	readonly polls: readonly Poll[];
}

function answeredAfter(time: number, durations: readonly number[]): Call[] {
	return durations.map((duration, row) => ({
		row,
		asked: time,
		answered: time + duration,
		outcome: 'ok',
		retry: false
	}));
}

function withRetry(time: number): Call[] {
	if (time !== POLL_SECONDS) {
		return answeredAfter(time, QUICK);
	}
	const calls = answeredAfter(time, QUICK);
	calls[6] = { row: 6, asked: time, answered: time + 10, outcome: 'Timeout', retry: false };
	calls.push({ row: 6, asked: time + 11, answered: time + 11.9, outcome: 'ok', retry: true });
	return calls;
}

export const POLL_EXAMPLES: readonly PollExample[] = [
	{
		id: 'normal',
		label: 'A normal minute',
		shortLabel: 'Normal',
		polls: pollsOf(POLL_TIMES, (time) => answeredAfter(time, QUICK))
	},
	{
		id: 'retry',
		label: 'A failed call',
		shortLabel: 'Failed call',
		polls: pollsOf(POLL_TIMES, withRetry)
	},
	{
		id: 'slow',
		label: 'A slow poll',
		shortLabel: 'Slow poll',
		polls: pollsOf(POLL_TIMES, (time) => answeredAfter(time, time === POLL_SECONDS ? SLOW : QUICK))
	}
];

/** What the chart shows, in words, for a screen reader. */
export function describePolls(item: PollExample): string {
	const times = item.polls.map((poll) => clock(poll.time)).join(', ');
	const opening = `Polls at ${times}, each ${CALLS_PER_POLL} calls made at the same time.`;
	const notes = item.polls.flatMap((poll, index) => notesOn(item.polls, index));
	return [opening, ...notes].join(' ');
}

function notesOn(polls: readonly Poll[], index: number): string[] {
	const poll = polls[index];
	if (poll.calls.length === 0) {
		const before = polls[index - 1];
		return [
			`The ${clock(before.time)} poll's last answer came at ${clock(lastAnswer(before))}, after the next poll's time, so the ${clock(poll.time)} poll is skipped and the positions it would have seen are lost.`
		];
	}
	return poll.calls
		.filter((call) => call.retry)
		.map(
			(call) =>
				`At the ${clock(poll.time)} poll one call timed out. Its retry starts at ${clock(call.asked)}, within ${RETRY_WINDOW_SECONDS} seconds of the poll time, and is answered.`
		);
}
