/**
 * The columns table of the data dictionary, read from its Markdown, so the
 * rows a phone shows come from the same table a computer shows. The table
 * sits under a "Columns" heading. A row with a bold name and no other cells
 * starts a group, and every other row is one column.
 */

export type Mode = 'Both' | 'Bus' | 'Rail';

/** A run of a meaning's text, which is either plain or inline code. */
export interface Segment {
	readonly text: string;
	readonly code: boolean;
}

export interface Column {
	readonly name: string;
	readonly type: string;
	readonly mode: Mode;
	readonly meaning: readonly Segment[];
}

export interface ColumnGroup {
	readonly name: string;
	readonly columns: readonly Column[];
}

const HEADING = '## Columns';
const HEADER = ['Column', 'Type', 'Mode', 'Meaning'];
const MODES: readonly string[] = ['Both', 'Bus', 'Rail'];
const GROUP_NAME = /^\*\*([^*]+)\*\*$/;
const COLUMN_NAME = /^`([a-z_]+)`$/;
/** Characters that would make Markdown of plain text, which a meaning is shown without. */
const MARKDOWN = /[*_[\]<>]/;

/** The groups of the columns table, or none for a doc without one. */
export function columnGroupsIn(markdown: string): ColumnGroup[] {
	const rows = tableRows(markdown);
	if (rows === null) {
		return [];
	}
	checkHeader(rows[0]);
	const groups: { name: string; columns: Column[] }[] = [];
	for (const cells of rows.slice(2)) {
		const group = GROUP_NAME.exec(cells[0]);
		if (group !== null && cells.slice(1).every((cell) => cell === '')) {
			groups.push({ name: group[1], columns: [] });
		} else if (groups.length === 0) {
			throw new Error(`a column must sit in a group, but ${cells[0]} comes before the first one`);
		} else {
			groups[groups.length - 1].columns.push(columnOf(cells));
		}
	}
	return groups;
}

function tableRows(markdown: string): string[][] | null {
	const lines = markdown.split('\n');
	const heading = lines.indexOf(HEADING);
	if (heading === -1) {
		return null;
	}
	const start = lines.findIndex((line, index) => index > heading && line.startsWith('|'));
	const rows: string[][] = [];
	for (const line of lines.slice(start)) {
		if (!line.startsWith('|')) {
			break;
		}
		rows.push(
			line
				.trim()
				.slice(1, -1)
				.split('|')
				.map((cell) => cell.trim())
		);
	}
	return rows;
}

function checkHeader(header: string[]): void {
	if (header.join('|') !== HEADER.join('|')) {
		throw new Error(
			`the columns table must have the cells ${HEADER.join(', ')}, got ${header.join(', ')}`
		);
	}
}

function columnOf(cells: string[]): Column {
	const [nameCell, type, mode, meaning] = cells;
	const name = COLUMN_NAME.exec(nameCell);
	if (name === null) {
		throw new Error(`a column's name must be one word in backticks, got ${nameCell}`);
	}
	if (!MODES.includes(mode)) {
		throw new Error(`column ${name[1]} must have the mode Both, Bus or Rail, got ${mode}`);
	}
	return { name: name[1], type, mode: mode as Mode, meaning: segmentsOf(name[1], meaning) };
}

function segmentsOf(column: string, meaning: string): Segment[] {
	const segments = meaning
		.split('`')
		.map((text, index) => ({ text, code: index % 2 === 1 }))
		.filter((segment) => segment.text !== '');
	for (const segment of segments) {
		if (!segment.code && MARKDOWN.test(segment.text)) {
			throw new Error(`column ${column}'s meaning may use only inline code, got "${segment.text}"`);
		}
	}
	return segments;
}

/** Whether a column holds values in the files of the given mode. */
export function holdsValuesFor(column: Column, mode: Mode): boolean {
	return mode === 'Both' || column.mode === 'Both' || column.mode === mode;
}
