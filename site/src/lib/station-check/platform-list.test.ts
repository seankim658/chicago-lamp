import { describe, expect, it } from 'vitest';
import { parsePlatformList } from './platform-list.ts';

const LIST = {
	lines: {
		Brn: { name: 'Brown', color: null },
		G: { name: 'Green', color: '#009B3A' }
	},
	stations: [
		{
			stationId: '40380',
			name: 'Clark/Lake',
			platforms: [
				{
					stopId: '30074',
					label: 'Elevated',
					lines: [
						{ routeId: 'G', destinations: ['Ashland/63rd', 'Cottage Grove'] },
						{ routeId: 'Brn', destinations: [] }
					]
				},
				{ stopId: '30075', label: null, lines: [{ routeId: 'Brn', destinations: ['Kimball'] }] }
			]
		}
	]
};

const BROWN = { routeId: 'Brn', name: 'Brown', color: null };
const GREEN = { routeId: 'G', name: 'Green', color: '#009B3A' };

function withPlatform(platform: unknown): unknown {
	return { ...LIST, stations: [{ ...LIST.stations[0], platforms: [platform] }] };
}

function withLine(line: unknown): unknown {
	return withPlatform({ stopId: '30074', label: 'Elevated', lines: [line] });
}

describe('parsePlatformList', () => {
	it('accepts a list the build drew, with each line resolved at its platforms', () => {
		expect(parsePlatformList(LIST)).toEqual({
			stations: [
				{
					stationId: '40380',
					name: 'Clark/Lake',
					platforms: [
						{
							stopId: '30074',
							label: 'Elevated',
							lines: [
								{ line: GREEN, destinations: ['Ashland/63rd', 'Cottage Grove'] },
								{ line: BROWN, destinations: [] }
							]
						},
						{ stopId: '30075', label: null, lines: [{ line: BROWN, destinations: ['Kimball'] }] }
					]
				}
			]
		});
	});

	it('accepts a list with no stations', () => {
		expect(parsePlatformList({ lines: {}, stations: [] })).toEqual({ stations: [] });
	});

	it.each([
		['nothing', null],
		['a list', []],
		['no lines', { stations: LIST.stations }],
		['no stations', { lines: LIST.lines }],
		['a line without a name', { ...LIST, lines: { G: { color: '#009B3A' } } }],
		[
			'a colour without a hash',
			{ ...LIST, lines: { ...LIST.lines, G: { name: 'Green', color: '009B3A' } } }
		],
		[
			'a colour in lower case',
			{ ...LIST, lines: { ...LIST.lines, G: { name: 'Green', color: '#009b3a' } } }
		],
		['a station without a name', { ...LIST, stations: [{ ...LIST.stations[0], name: '' }] }],
		[
			'a station without platforms',
			{ ...LIST, stations: [{ ...LIST.stations[0], platforms: [] }] }
		],
		[
			'a platform without a stop',
			withPlatform({ label: null, lines: LIST.stations[0].platforms[1].lines })
		],
		[
			'a platform with a numeric label',
			withPlatform({ ...LIST.stations[0].platforms[1], label: 3 })
		],
		['a platform without lines', withPlatform({ ...LIST.stations[0].platforms[1], lines: [] })],
		['a platform line the list does not name', withLine({ routeId: 'Red', destinations: [] })],
		['destinations that are not a list', withLine({ routeId: 'G', destinations: 'Kimball' })],
		['an empty destination', withLine({ routeId: 'G', destinations: [''] })]
	])('refuses %s', (_name, value) => {
		expect(parsePlatformList(value)).toBeNull();
	});
});
