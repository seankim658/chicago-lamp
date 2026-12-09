import { describe, expect, it } from 'vitest';
import { cacheRoute, offlinePaths } from './cache-plan.ts';

const SCOPE = 'https://lamp.example/';

const FILES = {
	immutable: [
		{ path: '_app/immutable/entry/app.abc.js' },
		{ path: '_app/immutable/assets/0.abc.css' },
		{ path: '_app/immutable/assets/inter-latin-400-normal.abc.woff2' },
		{ path: '_app/immutable/assets/inter-latin-400-normal.abc.woff' }
	],
	assets: [{ path: 'platforms.json' }, { path: 'map.json' }],
	prerendered: [{ path: '' }, { path: 'docs' }, { path: 'station-check' }]
};

const OFFLINE = new Set(offlinePaths(FILES));

function get(
	url: string,
	cache: RequestCache = 'default'
): { method: string; url: string; cache: RequestCache } {
	return { method: 'GET', url, cache };
}

describe('offlinePaths', () => {
	it('keeps the station check page, its code, styles and woff2 fonts, and the station list', () => {
		expect(offlinePaths(FILES)).toEqual([
			'_app/immutable/entry/app.abc.js',
			'_app/immutable/assets/0.abc.css',
			'_app/immutable/assets/inter-latin-400-normal.abc.woff2',
			'platforms.json',
			'station-check'
		]);
	});

	it('leaves out a station list the build could not draw', () => {
		expect(offlinePaths({ ...FILES, assets: [{ path: 'map.json' }] })).not.toContain(
			'platforms.json'
		);
	});
});

describe('cacheRoute', () => {
	it('answers the page from the network first', () => {
		expect(cacheRoute(get(`${SCOPE}station-check`), SCOPE, OFFLINE)).toEqual({
			path: 'station-check',
			strategy: 'network-first'
		});
	});

	it('finds the page behind a trailing slash, a query or a fragment', () => {
		for (const url of [
			`${SCOPE}station-check/`,
			`${SCOPE}station-check?from=footer`,
			`${SCOPE}station-check#top`
		]) {
			expect(cacheRoute(get(url), SCOPE, OFFLINE)?.path).toBe('station-check');
		}
	});

	it('answers the station list from the network first', () => {
		expect(cacheRoute(get(`${SCOPE}platforms.json`), SCOPE, OFFLINE)).toEqual({
			path: 'platforms.json',
			strategy: 'network-first'
		});
	});

	it('answers a built file from the cache first, since its name changes with its content', () => {
		expect(cacheRoute(get(`${SCOPE}_app/immutable/entry/app.abc.js`), SCOPE, OFFLINE)).toEqual({
			path: '_app/immutable/entry/app.abc.js',
			strategy: 'cache-first'
		});
	});

	it('leaves the clock check to the network', () => {
		const probe = { method: 'HEAD', url: SCOPE, cache: 'no-store' as const };

		expect(cacheRoute(probe, SCOPE, OFFLINE)).toBeNull();
	});

	it('leaves a request that asks for no stored copy to the network', () => {
		expect(cacheRoute(get(`${SCOPE}platforms.json`, 'no-store'), SCOPE, OFFLINE)).toBeNull();
	});

	it('leaves requests that are not GET to the network', () => {
		const post = { method: 'POST', url: `${SCOPE}station-check`, cache: 'default' as const };

		expect(cacheRoute(post, SCOPE, OFFLINE)).toBeNull();
	});

	it('leaves other sites to the network', () => {
		expect(cacheRoute(get('https://github.com/station-check'), SCOPE, OFFLINE)).toBeNull();
	});

	it('leaves the rest of the site to the network', () => {
		for (const path of [
			'',
			'docs',
			'map.json',
			'_app/immutable/assets/inter-latin-400-normal.abc.woff'
		]) {
			expect(cacheRoute(get(`${SCOPE}${path}`), SCOPE, OFFLINE)).toBeNull();
		}
	});

	it('works under a base path', () => {
		const scope = 'https://example.org/lamp/';

		expect(cacheRoute(get(`${scope}station-check`), scope, OFFLINE)?.path).toBe('station-check');
		expect(cacheRoute(get(`https://example.org/station-check`), scope, OFFLINE)).toBeNull();
	});
});
