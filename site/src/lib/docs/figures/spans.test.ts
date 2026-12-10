import { describe, expect, it } from 'vitest';
import { spanTicks, spanX } from './spans.ts';

const AXIS = { left: 0, right: 100, breakGap: 20 };

describe('a time axis in stretches', () => {
	it('places a time along a single stretch in proportion', () => {
		expect(spanX(AXIS, [[0, 400]], 100)).toBe(25);
	});

	it('shares the width between stretches by their length, leaving the break between', () => {
		const spans = [
			[0, 100],
			[1000, 1300]
		] as const;

		expect(spanX(AXIS, spans, 100)).toBe(20);
		expect(spanX(AXIS, spans, 1000)).toBe(40);
		expect(spanX(AXIS, spans, 1300)).toBe(100);
	});

	it('refuses a time in the break', () => {
		const spans = [
			[0, 100],
			[1000, 1300]
		] as const;

		expect(() => spanX(AXIS, spans, 500)).toThrow(/outside every stretch/);
	});

	it('labels each stretch from its own start', () => {
		const spans = [
			[0, 120],
			[1000, 1100]
		] as const;

		expect(spanTicks(spans, 60)).toEqual([0, 60, 120, 1000, 1060]);
	});
});
