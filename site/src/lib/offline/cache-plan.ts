/**
 * Which files the service worker keeps so the station check works without a
 * signal, and how it answers each request. The rest of the site is left to
 * the network, so only the station check is stored on observers' phones.
 */

const PAGE = 'station-check';
const STATION_LIST = 'platforms.json';
const BUILT_FILES = '_app/immutable/';

// Every browser with service workers reads woff2, so the woff copies would be wasted space.
const OFFLINE_BUILT_FILE = /\.(js|css|woff2)$/;

type FileList = readonly { path: string }[];

/** The build's files, with paths relative to the site's base, as SvelteKit lists them. */
export interface BuildFiles {
	immutable: FileList;
	assets: FileList;
	prerendered: FileList;
}

/**
 * Answer from the stored copy first, or from the network first with the stored
 * copy as the fallback.
 */
export type Strategy = 'cache-first' | 'network-first';

export interface CacheRoute {
	/** The stored copy's path, relative to the site's base. */
	path: string;
	strategy: Strategy;
}

/** The request fields a route depends on. */
export interface RequestFacts {
	method: string;
	url: string;
	cache: RequestCache;
}

/** Return the paths, relative to the site's base, to store at install. */
export function offlinePaths(files: BuildFiles): string[] {
	const paths: string[] = [];
	for (const { path } of files.immutable) {
		if (OFFLINE_BUILT_FILE.test(path)) paths.push(path);
	}
	for (const { path } of [...files.assets, ...files.prerendered]) {
		if (path === STATION_LIST || path === PAGE) paths.push(path);
	}
	return paths;
}

/**
 * Return how to answer a request, or null to leave it to the network.
 *
 * A request marked no-store is never answered from storage. The clock check
 * relies on this, since a stored `Date` header would give a wrong offset.
 */
export function cacheRoute(
	request: RequestFacts,
	scope: string,
	offline: ReadonlySet<string>
): CacheRoute | null {
	if (request.method !== 'GET' || request.cache === 'no-store') return null;
	const path = pathInScope(request.url, scope);
	if (path === null || !offline.has(path)) return null;
	return { path, strategy: path.startsWith(BUILT_FILES) ? 'cache-first' : 'network-first' };
}

function pathInScope(url: string, scope: string): string | null {
	const { origin, pathname } = new URL(url);
	const base = new URL(scope);
	if (origin !== base.origin || !pathname.startsWith(base.pathname)) return null;
	const path = pathname.slice(base.pathname.length);
	return path.endsWith('/') ? path.slice(0, -1) : path;
}
