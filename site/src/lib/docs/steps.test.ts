import { heading_slug } from 'mdsvex';
import { describe, expect, it } from 'vitest';
import { stepsIn, stepWithId } from './steps.ts';

const PAGE = `# Buses, step by step

Each night, pings become events.

## 1. Gather the day's pings

Words.

### A detail that is not a step

## 2. Match to CTA's schedule

## Known limits
`;

describe('the steps of a doc', () => {
	it('reads each numbered level-two heading as a step', () => {
		expect(stepsIn(PAGE, heading_slug)).toEqual([
			{ number: 1, title: "Gather the day's pings", id: '1-gather-the-days-pings' },
			{ number: 2, title: "Match to CTA's schedule", id: '2-match-to-ctas-schedule' }
		]);
	});

	it('finds no steps in a doc without numbered headings', () => {
		expect(stepsIn('# Known limits\n\n## Buses\n', heading_slug)).toEqual([]);
	});

	it('refuses steps with a gap in their numbers', () => {
		expect(() => stepsIn('## 1. One\n\n## 3. Three\n', heading_slug)).toThrow(
			'step 2 is numbered 3'
		);
	});

	it('refuses a step title written with Markdown', () => {
		expect(() => stepsIn('## 1. Read `trip_id`\n', heading_slug)).toThrow('must be plain text');
	});

	it('finds a step by the id of its heading', () => {
		const steps = stepsIn(PAGE, heading_slug);

		expect(stepWithId(steps, '2-match-to-ctas-schedule')?.number).toBe(2);
		expect(stepWithId(steps, 'known-limits')).toBeUndefined();
		expect(stepWithId(steps, undefined)).toBeUndefined();
	});
});
