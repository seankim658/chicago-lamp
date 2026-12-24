/**
 * The manifest, index.json, which lists every published file with its size,
 * row count and each feed's coverage.
 *
 * Its format is a published interface with its own version. This page reads
 * version 1 only, and refuses any other, since a new version may change what a
 * field means. A file of a kind or mode added later without a new version is
 * left out, so the page keeps working until it learns to show it.
 */

export const MANIFEST_VERSION = 1;

export type Mode = 'bus' | 'rail';
export type FileKind = 'events' | 'trip_coverage';

/** How much of one feed's polling succeeded in an event file's service hours. */
export interface FeedCoverage {
	readonly feed: string;
	readonly scheduledPolls: number;
	readonly successfulPolls: number;
	/** From 0 to 100, to two places. */
	readonly percent: number;
}

export interface PublishedFile {
	readonly path: string;
	readonly kind: FileKind;
	readonly mode: Mode;
	/** As YYYY-MM-DD. */
	readonly serviceDate: string;
	readonly rows: number;
	readonly sizeBytes: number;
	readonly pipelineVersion: string | null;
	/** When publishing last wrote the file, as a UTC time. */
	readonly writtenAt: string;
	/** Null for a trip coverage file, and for an event file whose coverage couldn't be worked out. */
	readonly coverage: readonly FeedCoverage[] | null;
}

export interface Manifest {
	readonly generatedAt: string;
	readonly notice: string;
	readonly dictionary: string;
	readonly files: readonly PublishedFile[];
}

/** One service date's files, each null when the date has none of that file. */
export interface ServiceDate {
	readonly date: string;
	readonly busEvents: PublishedFile | null;
	readonly railEvents: PublishedFile | null;
	readonly busTrips: PublishedFile | null;
	readonly railTrips: PublishedFile | null;
}

/** A manifest this page can't read, with the field that failed and its value. */
export class ManifestError extends Error {
	override name = 'ManifestError';
}

type Fields = Record<string, unknown>;

const MODES: readonly string[] = ['bus', 'rail'];
const KINDS: readonly string[] = ['events', 'trip_coverage'];
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const UTC_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/;

/** Return the manifest in `value`, the parsed JSON of index.json, or throw ManifestError. */
export function parseManifest(value: unknown): Manifest {
	const fields = object(value, 'the manifest');
	if (fields.manifest_version !== MANIFEST_VERSION) {
		fail('manifest_version', `be ${MANIFEST_VERSION}`, fields.manifest_version);
	}
	return {
		generatedAt: utcTime(fields.generated_at, 'generated_at'),
		notice: text(fields.notice, 'notice'),
		dictionary: text(fields.dictionary, 'dictionary'),
		files: publishedFiles(fields.files)
	};
}

/** Return each date's files, newest date first. */
export function serviceDates(manifest: Manifest): ServiceDate[] {
	const byDate = new Map<string, { -readonly [K in keyof ServiceDate]: ServiceDate[K] }>();
	for (const file of manifest.files) {
		const date = file.serviceDate;
		let entry = byDate.get(date);
		if (entry === undefined) {
			entry = { date, busEvents: null, railEvents: null, busTrips: null, railTrips: null };
			byDate.set(date, entry);
		}
		entry[slotOf(file)] = file;
	}
	return [...byDate.values()].sort((a, b) => b.date.localeCompare(a.date));
}

function slotOf(file: PublishedFile): 'busEvents' | 'railEvents' | 'busTrips' | 'railTrips' {
	if (file.kind === 'events') return file.mode === 'bus' ? 'busEvents' : 'railEvents';
	return file.mode === 'bus' ? 'busTrips' : 'railTrips';
}

function publishedFiles(value: unknown): PublishedFile[] {
	if (!Array.isArray(value)) fail('files', 'be a list', value);
	const files: PublishedFile[] = [];
	const seen = new Set<string>();
	value.forEach((item: unknown, index) => {
		const where = `files[${index}]`;
		const fields = object(item, where);
		if (!MODES.includes(String(fields.mode)) || !KINDS.includes(String(fields.kind))) return;
		const file = publishedFile(fields, where);
		if (seen.has(file.path)) fail(`${where}.path`, 'be listed once', file.path, ' again');
		seen.add(file.path);
		files.push(file);
	});
	return files;
}

function publishedFile(fields: Fields, where: string): PublishedFile {
	const kind = fields.kind as FileKind;
	const mode = fields.mode as Mode;
	const serviceDate = calendarDate(fields.service_date, `${where}.service_date`);
	const path = `${mode}/${kind}/${serviceDate}.parquet`;
	if (fields.path !== path) fail(`${where}.path`, `be ${JSON.stringify(path)}`, fields.path);
	return {
		path,
		kind,
		mode,
		serviceDate,
		rows: count(fields.rows, `${where}.rows`),
		sizeBytes: count(fields.size_bytes, `${where}.size_bytes`),
		pipelineVersion: optionalText(fields.pipeline_version, `${where}.pipeline_version`),
		writtenAt: utcTime(fields.written_at, `${where}.written_at`),
		coverage: coverageList(fields.coverage, `${where}.coverage`)
	};
}

function coverageList(value: unknown, where: string): FeedCoverage[] | null {
	if (value === null) return null;
	if (!Array.isArray(value)) fail(where, 'be a list or null', value);
	return value.map((item: unknown, index) => feedCoverage(item, `${where}[${index}]`));
}

function feedCoverage(value: unknown, where: string): FeedCoverage {
	const fields = object(value, where);
	const scheduledPolls = count(fields.scheduled_polls, `${where}.scheduled_polls`);
	const successfulPolls = count(fields.successful_polls, `${where}.successful_polls`);
	if (successfulPolls > scheduledPolls) {
		fail(
			`${where}.successful_polls`,
			`be at most the ${scheduledPolls} scheduled`,
			successfulPolls
		);
	}
	const percent = fields.percent;
	if (typeof percent !== 'number' || !(percent >= 0 && percent <= 100)) {
		fail(`${where}.percent`, 'be a number from 0 to 100', percent);
	}
	const feed = text(fields.feed, `${where}.feed`);
	if (feed === '') fail(`${where}.feed`, 'name a feed', feed);
	return { feed, scheduledPolls, successfulPolls, percent };
}

function object(value: unknown, where: string): Fields {
	if (typeof value !== 'object' || value === null || Array.isArray(value)) {
		fail(where, 'be a JSON object', value);
	}
	return value as Fields;
}

function text(value: unknown, where: string): string {
	if (typeof value !== 'string') fail(where, 'be text', value);
	return value;
}

function optionalText(value: unknown, where: string): string | null {
	return value === null ? null : text(value, where);
}

function count(value: unknown, where: string): number {
	if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0) {
		fail(where, 'be a whole number of 0 or more', value);
	}
	return value;
}

function calendarDate(value: unknown, where: string): string {
	const real = typeof value === 'string' && DATE.test(value) && isRealDate(value);
	if (!real) fail(where, 'be a date such as 2026-12-18', value);
	return value as string;
}

function isRealDate(value: string): boolean {
	const time = Date.parse(`${value}T00:00:00Z`);
	return Number.isFinite(time) && new Date(time).toISOString().startsWith(value);
}

function utcTime(value: unknown, where: string): string {
	const valid =
		typeof value === 'string' && UTC_TIME.test(value) && Number.isFinite(Date.parse(value));
	if (!valid) fail(where, 'be a UTC time such as 2026-12-20T09:54:40Z', value);
	return value as string;
}

function fail(where: string, rule: string, value: unknown, suffix = ''): never {
	throw new ManifestError(`${where} must ${rule}, got ${described(value)}${suffix}`);
}

function described(value: unknown): string {
	if (value === undefined) return 'nothing';
	if (Array.isArray(value)) return 'a list';
	if (typeof value === 'object' && value !== null) return 'an object';
	return JSON.stringify(value);
}
