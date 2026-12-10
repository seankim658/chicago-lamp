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
	it('sees all but one trip on a full day', () => {
		expect(values('full')).toEqual(['39', '38', '97%']);
	});

	it('loses most of a block while collection fails', () => {
		expect(values('fail')).toEqual(['39', '35', '90%']);
		expect(exampleById('fail').blocks[2]).toMatchObject({ scheduled: 5, seen: 1 });
	});

	it('counts as many journeys as trips when one splits, but still sees one trip fewer', () => {
		const blocks = exampleById('split').blocks;
		const observed = blocks.reduce((sum, block) => sum + block.observed, 0);

		expect(observed).toBe(39);
		expect(values('split')).toEqual(['39', '38', '97%']);
		expect(blocks[1].extras).toBe(1);
		expect(blocks[4].fragments).toBe(1);
	});

	it('names a block by its hours', () => {
		expect(blockHours(9)).toBe('9 a.m. to noon');
		expect(blockHours(24)).toBe('midnight to 3 a.m.');
	});

	it('describes the blocks that fall short', () => {
		expect(describeCoverage(exampleById('fail'))).toBe(
			'One route and direction over one service date, in eight blocks of 3 hours. ' +
				"Every block's trips are seen except 1 of 5 trips from 9 a.m. to noon. " +
				'Collection was failing from 9 a.m. to noon. 35 of 39 trips are seen.'
		);
	});
});
