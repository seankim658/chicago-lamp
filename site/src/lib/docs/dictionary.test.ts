import { describe, expect, it } from 'vitest';
import { columnGroupsIn, holdsValuesFor } from './dictionary.ts';

const DOC = `# Data dictionary

## Columns

| Column           | Type   | Mode | Meaning                          |
| ---------------- | ------ | ---- | -------------------------------- |
| **Trip**         |        |      |                                  |
| \`mode\`           | string | Both | \`bus\` or \`rail\`.                 |
| \`pattern_id\`     | string | Bus  | The Bus Tracker pattern.         |
| **Stop**         |        |      |                                  |
| \`parent_station\` | string | Rail | The GTFS station.                |

## Known limits
`;

function table(...rows: string[]): string {
	return [
		'## Columns',
		'',
		'| Column | Type | Mode | Meaning |',
		'| --- | --- | --- | --- |',
		...rows
	].join('\n');
}

describe('the columns of the data dictionary', () => {
	it('reads each group and its columns', () => {
		const groups = columnGroupsIn(DOC);

		expect(groups.map((group) => group.name)).toEqual(['Trip', 'Stop']);
		expect(groups[0].columns.map((column) => [column.name, column.type, column.mode])).toEqual([
			['mode', 'string', 'Both'],
			['pattern_id', 'string', 'Bus']
		]);
	});

	it('keeps inline code in a meaning apart from its plain text', () => {
		const [mode] = columnGroupsIn(DOC)[0].columns;

		expect(mode.meaning).toEqual([
			{ text: 'bus', code: true },
			{ text: ' or ', code: false },
			{ text: 'rail', code: true },
			{ text: '.', code: false }
		]);
	});

	it('finds no columns in a doc without the table', () => {
		expect(columnGroupsIn('# Known limits\n\nWords.\n')).toEqual([]);
	});

	it('refuses a table with other cells in its header', () => {
		expect(() =>
			columnGroupsIn('## Columns\n\n| Column | Type | Meaning |\n| --- | --- | --- |\n')
		).toThrow('must have the cells Column, Type, Mode, Meaning');
	});

	it('refuses a column before the first group', () => {
		expect(() => columnGroupsIn(table('| `mode` | string | Both | Words. |'))).toThrow(
			'comes before the first one'
		);
	});

	it('refuses a mode other than Both, Bus or Rail', () => {
		expect(() =>
			columnGroupsIn(table('| **Trip** | | | |', '| `mode` | string | Train | Words. |'))
		).toThrow('got Train');
	});

	it('refuses a meaning written with Markdown other than inline code', () => {
		expect(() =>
			columnGroupsIn(
				table('| **Trip** | | | |', '| `mode` | string | Both | See [the guide](buses.md). |')
			)
		).toThrow('may use only inline code');
	});

	it('shows a column for a mode when it holds values in that mode', () => {
		const [trip, stop] = columnGroupsIn(DOC);

		expect(holdsValuesFor(trip.columns[1], 'Bus')).toBe(true);
		expect(holdsValuesFor(trip.columns[1], 'Rail')).toBe(false);
		expect(holdsValuesFor(stop.columns[0], 'Rail')).toBe(true);
		expect(holdsValuesFor(trip.columns[0], 'Rail')).toBe(true);
	});
});
