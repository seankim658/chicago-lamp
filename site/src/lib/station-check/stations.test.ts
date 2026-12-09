import { describe, expect, it } from 'vitest';
import type { Line, Station } from './platform-list.ts';
import { destinationsText, searchStations, stationLines } from './stations.ts';

const BLUE: Line = { routeId: 'Blue', name: 'Blue', color: '#00A1DE' };
const BROWN: Line = { routeId: 'Brn', name: 'Brown', color: '#62361B' };
const GREEN: Line = { routeId: 'G', name: 'Green', color: '#009B3A' };

function station(name: string, lines: Line[][] = [[BLUE]]): Station {
	return {
		stationId: name,
		name,
		platforms: lines.map((atPlatform, index) => ({
			stopId: `${name}-${index}`,
			label: null,
			lines: atPlatform.map((line) => ({ line, destinations: [] }))
		}))
	};
}

const STATIONS = [
	station('Belmont'),
	station('Clark/Division'),
	station('Clark/Lake'),
	station("O'Hare"),
	station('Washington/Wells'),
	station('Wellington')
];

function names(stations: Station[]): string[] {
	return stations.map((found) => found.name);
}

describe('searchStations', () => {
	it('finds stations ignoring case, spaces and punctuation', () => {
		expect(names(searchStations(STATIONS, 'ohare'))).toEqual(["O'Hare"]);
		expect(names(searchStations(STATIONS, 'CLARK LAKE'))).toEqual(['Clark/Lake']);
	});

	it('lists names that start with the query before names that only hold it', () => {
		expect(names(searchStations(STATIONS, 'well'))).toEqual(['Wellington', 'Washington/Wells']);
	});

	it('matches every station for an empty query', () => {
		expect(names(searchStations(STATIONS, ' '))).toEqual(names(STATIONS));
	});

	it('matches nothing for a query no name holds', () => {
		expect(searchStations(STATIONS, 'Midway')).toEqual([]);
	});
});

describe('stationLines', () => {
	it('lists each line at any platform once, by name', () => {
		const clarkLake = station('Clark/Lake', [[GREEN, BROWN], [BROWN], [BLUE]]);

		expect(stationLines(clarkLake)).toEqual([BLUE, BROWN, GREEN]);
	});
});

describe('destinationsText', () => {
	it('joins a line’s destinations with "or"', () => {
		expect(destinationsText(['Cottage Grove', 'Ashland/63rd'])).toBe(
			'Cottage Grove or Ashland/63rd'
		);
		expect(destinationsText([])).toBe('');
	});
});
