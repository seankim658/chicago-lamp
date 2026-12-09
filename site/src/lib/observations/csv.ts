/**
 * Observers' platform timings, written as CSV in the shared observation format.
 *
 * The format is defined once, beside the Python schemas, so the comparison
 * command reads exactly the columns written here. A change to the format must
 * come with a change here, or writing refuses to start.
 */

import format from '../../../../packages/shared/lamp-schemas/src/lamp_schemas/observations.json';

export interface Observation {
	readonly observationId: string;
	readonly stopId: string;
	readonly routeId: string | null;
	/** The moment the train stopped, in milliseconds since 1970-01-01 UTC, after the clock correction. */
	readonly observedUtcMs: number;
	readonly clockOffsetMs: number;
	/** When the offset was last measured, by the corrected clock. Never after `observedUtcMs`. */
	readonly clockCheckedUtcMs: number;
}

/** The format this writer understands, as name, type and whether a value is required. */
const VERSION = 1;
const COLUMNS = [
	['format_version', 'integer', true],
	['observation_id', 'text', true],
	['stop_id', 'text', true],
	['route_id', 'text', false],
	['observed_utc_ms', 'integer', true],
	['clock_offset_ms', 'integer', true],
	['clock_checked_utc_ms', 'integer', true]
] as const;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const NEEDS_QUOTES = /[",\r\n]/;
const LINE_END = '\r\n';

/** Return a CSV file of the observations, with a header row naming every column. */
export function observationsCsv(observations: readonly Observation[]): string {
	checkFormat();
	const header = COLUMNS.map(([name]) => name);
	const rows = observations.map((observation) => rowOf(observation).map(field));
	return [header, ...rows].map((row) => row.join(',') + LINE_END).join('');
}

function checkFormat(): void {
	const shared = format.columns.map(({ name, type, required }) => [name, type, required]);
	const matches = format.version === VERSION && JSON.stringify(shared) === JSON.stringify(COLUMNS);
	if (!matches) {
		throw new Error(
			`the writer understands version ${VERSION} of the observation format, ` +
				`but the format is version ${format.version} with other columns`
		);
	}
}

function rowOf(observation: Observation): string[] {
	const { observationId, stopId, routeId, observedUtcMs, clockOffsetMs, clockCheckedUtcMs } =
		observation;
	if (!UUID.test(observationId)) {
		throw new Error(`observation_id must be a lower-case hyphenated UUID, not ${observationId}`);
	}
	if (stopId === '') {
		throw new Error(`stop_id is required but empty in observation ${observationId}`);
	}
	const observed = wholeNumber('observed_utc_ms', observedUtcMs);
	const offset = wholeNumber('clock_offset_ms', clockOffsetMs);
	const checked = wholeNumber('clock_checked_utc_ms', clockCheckedUtcMs);
	if (clockCheckedUtcMs > observedUtcMs) {
		throw new Error(`clock_checked_utc_ms ${checked} is after observed_utc_ms ${observed}`);
	}
	return [String(VERSION), observationId, stopId, routeId ?? '', observed, offset, checked];
}

function wholeNumber(name: string, value: number): string {
	if (!Number.isSafeInteger(value)) {
		throw new Error(`${name} must be a whole number, not ${value}`);
	}
	return String(value);
}

function field(value: string): string {
	return NEEDS_QUOTES.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
}
