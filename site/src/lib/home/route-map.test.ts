import { describe, expect, it } from 'vitest';
import { parseRouteMap } from './route-map.ts';

const MAP = {
	viewBox: '150 -109 1648 2470',
	rail: 'M0 0 10 10',
	bus: ['M0 0 5 5', '', 'M1 1 2 2'],
	stops: 'M3 3h0'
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
		['no stops', { viewBox: MAP.viewBox, rail: MAP.rail, bus: MAP.bus }]
	])('refuses %s', (_name, value) => {
		expect(parseRouteMap(value)).toBeNull();
	});
});
