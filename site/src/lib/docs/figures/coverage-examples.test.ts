import { describe, expect, it } from 'vitest';
import {
	blockHours,
	COVERAGE_EXAMPLES,
	coverageReadout,
	describeCoverage,
	type CoverageExample
} from './coverage-examples.ts';

function exampleById(id: string): CoverageExample {
	const found = COVERAGE_EXAMPLES.find((item) => item.id === id);
	if (found === undefined) {
		throw new Error(`no example is named ${id}`);
	}
	return found;
}

function values(id: string): string[] {
	return coverageReadout(exampleById(id)).map((cell) => cell.value);
}

describe('the coverage examples', () => {
	it('sees every trip but the one CTA cancelled on a full day', () => {
		expect(values('full')).toEqual(['39', '1', '38', '100%']);
	});

	it('leaves the cancelled trip out of its block on every day', () => {
		for (const example of COVERAGE_EXAMPLES) {
			expect(example.blocks[5]).toMatchObject({ scheduled: 7, seen: 6, cancelled: 1 });
		}
	});

	it('loses most of a block while collection fails', () => {
		expect(values('fail')).toEqual(['39', '1', '34', '89%']);
		expect(exampleById('fail').blocks[2]).toMatchObject({ scheduled: 5, seen: 1 });
	});

	it('sees the trip of a split journey once and misses a trip seen only as a fragment', () => {
		const blocks = exampleById('split').blocks;

		expect(values('split')).toEqual(['39', '1', '37', '97%']);
		expect(blocks[1]).toMatchObject({ scheduled: 7, seen: 7, extras: 1 });
		expect(blocks[4]).toMatchObject({ scheduled: 6, seen: 5, fragments: 1 });
	});

	it('names a block by its hours', () => {
		expect(blockHours(9)).toBe('9 a.m. to noon');
		expect(blockHours(24)).toBe('midnight to 3 a.m.');
	});

	it('describes a day with no trip missed', () => {
		expect(describeCoverage(exampleById('full'))).toBe(
			'One route and direction over one service date, in eight blocks of 3 hours. ' +
				'Every trip not cancelled is seen. ' +
				'1 trip, cancelled by CTA, is left out of the share. ' +
				'38 of 38 trips not cancelled are seen.'
		);
	});

	it('describes the blocks that fall short', () => {
		expect(describeCoverage(exampleById('fail'))).toBe(
			'One route and direction over one service date, in eight blocks of 3 hours. ' +
				"Every block's trips not cancelled are seen except 1 of 5 trips from 9 a.m. to noon. " +
				'Collection was failing from 9 a.m. to noon. ' +
				'1 trip, cancelled by CTA, is left out of the share. ' +
				'34 of 38 trips not cancelled are seen.'
		);
	});
});
