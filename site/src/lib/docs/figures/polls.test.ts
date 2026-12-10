import { describe, expect, it } from 'vitest';
import { POLL_EXAMPLES } from './poll-examples.ts';
import { coverageOf, pollsOf, type Call } from './polls.ts';

function call(row: number, asked: number, answered: number, retry = false): Call {
	return { row, asked, answered, outcome: 'ok', retry };
}

function exampleById(id: string) {
	const found = POLL_EXAMPLES.find((item) => item.id === id);
	if (found === undefined) {
		throw new Error(`no example is named ${id}`);
	}
	return found;
}

describe('polls on the clock', () => {
	it('runs every poll when each finishes before the next poll time', () => {
		const polls = pollsOf([0, 30, 60], (time) => [call(0, time, time + 1)]);

		expect(polls.map((poll) => poll.calls.length)).toEqual([1, 1, 1]);
	});

	it('skips a poll whose time comes before the last answer of the poll before it', () => {
		const polls = pollsOf([0, 30, 60], (time) => [call(0, time, time === 0 ? 31 : time + 1)]);

		expect(polls.map((poll) => coverageOf(poll))).toEqual(['1 ok', 'Skipped, so no rows', '1 ok']);
	});

	it('refuses a retry that starts more than 20 seconds after its poll', () => {
		expect(() =>
			pollsOf([0], (time) => [
				{ row: 0, asked: time, answered: time + 10, outcome: 'Timeout', retry: false },
				call(0, time + 21, time + 22, true)
			])
		).toThrow('at most 20 seconds after its poll');
	});
});

describe('the poll-clock examples', () => {
	it('logs every call of a normal minute as ok', () => {
		expect(exampleById('normal').polls.map(coverageOf)).toEqual([
			'13 ok',
			'13 ok',
			'13 ok',
			'13 ok'
		]);
	});

	it('logs the failed call and its successful retry', () => {
		expect(coverageOf(exampleById('retry').polls[1])).toBe('12 ok, 1 Timeout then ok on retry');
	});

	it('skips the poll after the slow one', () => {
		expect(exampleById('slow').polls.map(coverageOf)).toEqual([
			'13 ok',
			'13 ok',
			'Skipped, so no rows',
			'13 ok'
		]);
	});
});
