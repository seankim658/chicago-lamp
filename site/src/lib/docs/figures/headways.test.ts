import { describe, expect, it } from 'vitest';
import { headwaysAt, type Bus } from './headways.ts';

const STOP = 6000;

/** A bus passing the stop at 20 feet a second, with a ping every 30 seconds from its start. */
function bus(name: string, start: number, changes: Partial<Bus> = {}): Bus {
	const pings = [];
	for (let offset = 0; offset <= 600; offset += 30) {
		pings.push({ seconds: start + offset, feet: 20 * offset });
	}
	return { name, route: '1', direction: 'Northbound', sameDate: true, pings, ...changes };
}

/** The same bus with its pings strictly between two offsets from its start left out. */
function withGap(item: Bus, from: number, to: number): Bus {
	const start = item.pings[0].seconds;
	const pings = item.pings.filter(
		(ping) => ping.seconds - start <= from || ping.seconds - start >= to
	);
	return { ...item, pings };
}

function summary(buses: Bus[]) {
	return headwaysAt(buses, STOP).map((row) => [row.bus, row.headway, row.reason]);
}

describe('headways at a stop', () => {
	it('gives the first bus at the stop no headway', () => {
		expect(summary([bus('A', 0)])).toEqual([['A', null, 'first at the stop']]);
	});

	it('measures each headway from the bus before', () => {
		expect(summary([bus('A', 0), bus('B', 540)])).toEqual([
			['A', null, 'first at the stop'],
			['B', 540, null]
		]);
	});

	it('takes the bus before by departure, not by the order buses are given', () => {
		expect(summary([bus('B', 540), bus('A', 0)])[0]).toEqual(['B', 540, null]);
	});

	it('compares only buses on the same route and direction', () => {
		const rows = summary([bus('A', 0), bus('X', 200, { route: '2' }), bus('B', 540)]);

		expect(rows[2]).toEqual(['B', 540, null]);
	});

	it('gives a bus with no direction no headway', () => {
		expect(summary([bus('A', 0), bus('B', 540, { direction: null })])[1]).toEqual([
			'B',
			null,
			'no direction'
		]);
	});

	it('leaves a headway null when a bus with no direction left between', () => {
		const rows = summary([bus('A', 0), bus('X', 200, { direction: null }), bus('B', 540)]);

		expect(rows[2]).toEqual(['B', null, 'unseen bus between']);
	});

	it('gives a bus with no time at the stop no departure and no headway', () => {
		expect(summary([withGap(bus('A', 0), 270, 420)])).toEqual([['A', null, 'no departure']]);
	});

	it('leaves a headway null when an untimed bus could have left between', () => {
		const rows = summary([bus('A', 0), withGap(bus('X', 200), 270, 420), bus('B', 900)]);

		expect(rows[2]).toEqual(['B', null, 'unseen bus between']);
	});

	it('keeps a headway when an untimed bus could only have left outside it', () => {
		const rows = summary([withGap(bus('X', 0), 270, 420), bus('A', 600), bus('B', 1200)]);

		expect(rows[2]).toEqual(['B', 600, null]);
	});

	it('leaves a headway null when a bus of another service date was out between', () => {
		const rows = summary([bus('A', 0), bus('N', 100, { sameDate: false }), bus('B', 1200)]);

		expect(rows).toEqual([
			['A', null, 'first at the stop'],
			['B', null, 'other service date between']
		]);
	});

	it('ignores a bus of another service date on another route', () => {
		const other = bus('N', 100, { sameDate: false, route: '2' });

		expect(summary([bus('A', 0), other, bus('B', 1200)])[1]).toEqual(['B', 1200, null]);
	});
});
