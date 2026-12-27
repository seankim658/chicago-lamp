import { describe, expect, it } from 'vitest';
import { namePoint, nudge, parseRouteMap, type RailLine } from './route-map.ts';

const RED: RailLine = {
	routeId: 'Red',
	name: 'Red',
	color: '#C60C30',
	path: 'M1148 450 1349 2102'
};
const MAP = {
	viewBox: '150 -109 1648 2470',
	rail: [RED, { ...RED, routeId: 'New', name: 'New', color: null }],
	bus: ['M0 0 5 5', '', 'M1 1 2 2'],
	stops: 'M3 3h0'
};

describe('parseRouteMap', () => {
	it('accepts a map the build drew', () => {
		expect(parseRouteMap(MAP)).toEqual({
			frame: { left: 150, top: -109, width: 1648, height: 2470 },
			rail: MAP.rail,
			bus: MAP.bus,
			stops: MAP.stops
		});
	});

	it.each([
		['nothing', null],
		['a list', []],
		['a view box that is not four numbers', { ...MAP, viewBox: '0 0 100' }],
		['a view box with no width', { ...MAP, viewBox: '0 0 0 100' }],
		['rail that is not a list of lines', { ...MAP, rail: 'M0 0 5 5' }],
		['a line without a name', { ...MAP, rail: [{ ...RED, name: undefined }] }],
		['a colour that is not a hex colour', { ...MAP, rail: [{ ...RED, color: 'red' }] }],
		['a line that is not path data', { ...MAP, rail: [{ ...RED, path: '' }] }],
		['bus bands that are not a list', { ...MAP, bus: 'M0 0 5 5' }],
		['a bus band that is not path data', { ...MAP, bus: ['M0 0 5 5', null] }],
		['no stops', { ...MAP, stops: undefined }]
	])('refuses %s', (_name, value) => {
		expect(parseRouteMap(value)).toBeNull();
	});
});

describe('namePoint', () => {
	it('names a line it has no place for where the line starts', () => {
		expect(namePoint({ ...RED, routeId: 'New' })).toEqual([1148, 450]);
	});

	it('names a known line in its own place, not where the line starts', () => {
		expect(namePoint(RED)).not.toEqual([1148, 450]);
	});
});

describe('nudge', () => {
	it('moves a line aside when it would hide the line beside it', () => {
		expect(nudge(RED)).not.toEqual([0, 0]);
	});

	it('leaves any other line where the schedule puts it', () => {
		expect(nudge({ ...RED, routeId: 'New' })).toEqual([0, 0]);
	});
});
