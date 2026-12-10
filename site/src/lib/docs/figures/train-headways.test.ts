import { describe, expect, it } from 'vitest';
import { trainHeadwaysAt, type TrainRun } from './train-headways.ts';

/** A run heading for B, then C, then D, reporting every 30 seconds from its start. */
function run(name: string, start: number, changes: Partial<TrainRun> = {}): TrainRun {
	const reports = [];
	for (let offset = 0; offset <= 390; offset += 30) {
		const station = offset < 120 ? 'B' : offset < 270 ? 'C' : 'D';
		reports.push({ seconds: start + offset, station });
	}
	return { run: name, route: 'Red', reports, ...changes };
}

/** The same run with its reports strictly between two offsets from its start left out. */
function withGap(item: TrainRun, from: number, to: number): TrainRun {
	const start = item.reports[0].seconds;
	const reports = item.reports.filter(
		(report) => report.seconds - start <= from || report.seconds - start >= to
	);
	return { ...item, reports };
}

function summary(runs: TrainRun[]) {
	return trainHeadwaysAt(runs, 'C').map((row) => [row.run, row.headway, row.reason]);
}

describe('headways at a platform', () => {
	it('times the arrival halfway across the change of next station', () => {
		expect(trainHeadwaysAt([run('401', 0)], 'C')[0].arrival).toBe(255);
	});

	it('gives the first train at the platform no headway', () => {
		expect(summary([run('401', 0)])).toEqual([['401', null, 'first at the platform']]);
	});

	it('measures each headway from the train before', () => {
		expect(summary([run('401', 0), run('402', 480)])[1]).toEqual(['402', 480, null]);
	});

	it('compares only trains on the same route', () => {
		const rows = summary([run('401', 0), run('901', 200, { route: 'Brn' }), run('402', 480)]);

		expect(rows[2]).toEqual(['402', 480, null]);
	});

	it('gives a train no headway more than an hour after the train before', () => {
		expect(summary([run('401', 0), run('402', 3601)])[1]).toEqual([
			'402',
			null,
			'after a long gap'
		]);
	});

	it('keeps a headway of exactly an hour', () => {
		expect(summary([run('401', 0), run('402', 3600)])[1]).toEqual(['402', 3600, null]);
	});

	it('gives a train whose reports are too far apart no time at the platform', () => {
		expect(summary([withGap(run('401', 0), 180, 330)])).toEqual([['401', null, 'no time']]);
	});

	it('leaves a headway null when an untimed train could have arrived between', () => {
		const rows = summary([run('401', 0), withGap(run('402', 300), 180, 330), run('403', 900)]);

		expect(rows[2]).toEqual(['403', null, 'unseen train between']);
	});

	it('keeps a headway when an untimed train could only have arrived outside it', () => {
		const rows = summary([withGap(run('400', 0), 180, 330), run('401', 600), run('402', 1200)]);

		expect(rows[2]).toEqual(['402', 600, null]);
	});

	it('counts an untimed train as unseen for only 30 minutes after its last report', () => {
		const silent: TrainRun = {
			run: '400',
			route: 'Red',
			reports: [
				...run('400', 0).reports.filter((report) => report.seconds <= 180),
				{ seconds: 2400, station: 'D' }
			]
		};
		const rows = summary([silent, run('401', 2100), run('402', 2700)]);

		expect(rows[2]).toEqual(['402', 600, null]);
	});

	it('never counts a train as unseen between itself and the train before', () => {
		const stations = ['B', 'C', 'C', 'D', 'D', 'E', 'C', 'C', 'D'];
		const times = [0, 30, 60, 210, 240, 270, 300, 330, 360];
		const loop: TrainRun = {
			run: '401',
			route: 'Red',
			reports: stations.map((station, index) => ({ seconds: times[index], station }))
		};
		const other: TrainRun = {
			run: '402',
			route: 'Red',
			reports: [
				{ seconds: 100, station: 'C' },
				{ seconds: 140, station: 'C' },
				{ seconds: 160, station: 'D' }
			]
		};

		expect(summary([loop, other])).toEqual([
			['401', null, 'no time'],
			['401', 195, null],
			['402', null, 'first at the platform']
		]);
	});
});
