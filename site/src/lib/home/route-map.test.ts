import { describe, expect, it } from 'vitest';
import { framedViewBox, parseRouteMap, type RouteMap } from './route-map.ts';

const MAP = {
	viewBox: '150 -109 1648 2470',
	rail: 'M0 0 10 10',
	bus: ['M0 0 5 5', '', 'M1 1 2 2'],
	stops: 'M3 3h0',
	loop: [1335, 1214]
};

describe('parseRouteMap', () => {
	it('accepts a map the build drew', () => {
		expect(parseRouteMap(MAP)).toEqual(MAP);
	});

	it.each([
		['nothing', null],
		['a list', []],
		['a view box that is not four numbers', { ...MAP, viewBox: '0 0 100' }],
		['rail that is not path data', { ...MAP, rail: 3 }],
		['bus bands that are not a list', { ...MAP, bus: 'M0 0 5 5' }],
		['a bus band that is not path data', { ...MAP, bus: ['M0 0 5 5', null] }],
		['no stops', { viewBox: MAP.viewBox, rail: MAP.rail, bus: MAP.bus, loop: MAP.loop }],
		['no Loop', { viewBox: MAP.viewBox, rail: MAP.rail, bus: MAP.bus, stops: MAP.stops }],
		['a Loop that is not two numbers', { ...MAP, loop: [1335] }],
		['a Loop with a coordinate that is not a number', { ...MAP, loop: [1335, '1214'] }]
	])('refuses %s', (_name, value) => {
		expect(parseRouteMap(value)).toBeNull();
	});
});

describe('framedViewBox', () => {
	const routeMap = MAP as unknown as RouteMap;

	function box(viewBox: string): number[] {
		return viewBox.split(' ').map(Number);
	}

	it('shows the whole network width at zoom 1', () => {
		const [, , width] = box(
			framedViewBox(routeMap, { width: 100, height: 100 }, { zoom: 1, loopAcross: 0.5 })
		);
		expect(width).toBe(1648);
	});

	it('divides the network width by the zoom', () => {
		const [, , width] = box(
			framedViewBox(routeMap, { width: 100, height: 100 }, { zoom: 2, loopAcross: 0.5 })
		);
		expect(width).toBe(824);
	});

	it('keeps the same width of map however tall the box is', () => {
		const framing = { zoom: 2, loopAcross: 0.8 };
		const [left, , width] = box(framedViewBox(routeMap, { width: 1600, height: 900 }, framing));
		const [tallLeft, , tallWidth] = box(
			framedViewBox(routeMap, { width: 1600, height: 1400 }, framing)
		);
		expect([tallLeft, tallWidth]).toEqual([left, width]);
	});

	it('places the Loop halfway down and the asked share of the way across', () => {
		const [left, top, width, height] = box(
			framedViewBox(routeMap, { width: 1600, height: 1000 }, { zoom: 2, loopAcross: 0.8 })
		);
		// Each value is rounded to a whole map unit, so the Loop can move by up to one.
		expect(Math.abs(left + 0.8 * width - 1335)).toBeLessThanOrEqual(1);
		expect(Math.abs(top + height / 2 - 1214)).toBeLessThanOrEqual(1);
	});

	it('matches the shape of the box it fills', () => {
		const [, , width, height] = box(
			framedViewBox(routeMap, { width: 1600, height: 1000 }, { zoom: 2, loopAcross: 0.8 })
		);
		expect(width / height).toBeCloseTo(1.6, 2);
	});
});
