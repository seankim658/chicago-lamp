/**
 * Keep the station check working without a signal, once it has loaded.
 *
 * Install stores the files the page needs in a cache named for this build, and
 * activate deletes every older cache. Only install writes to the cache, so a
 * stored page always matches the stored code it loads.
 *
 * If a deployed worker ever misbehaves, replace this file with one that
 * deletes every cache and calls self.registration.unregister() on activate.
 * Browsers check for a new worker on each visit, so the fix spreads by itself.
 */

import { version } from '$app/env';
import { assets, immutable, prerendered } from '$app/manifest';
import { self } from '$app/service-worker';
import { cacheRoute, offlinePaths, type CacheRoute } from '#lib/offline/cache-plan.ts';

const CACHE = `station-check-${version}`;

// How long a weak signal may hold up the page before the stored copy answers.
const NETWORK_WAIT_MS = 4000;

const OFFLINE_PATHS = offlinePaths({ immutable, assets, prerendered });
const OFFLINE = new Set(OFFLINE_PATHS);

self.addEventListener('install', (event) => {
	event.waitUntil(storeOfflineFiles());
});

self.addEventListener('activate', (event) => {
	event.waitUntil(deleteOldCaches());
});

self.addEventListener('fetch', (event) => {
	const route = cacheRoute(event.request, self.registration.scope, OFFLINE);
	if (route !== null) event.respondWith(answer(event.request, route));
});

async function storeOfflineFiles(): Promise<void> {
	const cache = await caches.open(CACHE);
	await Promise.all(OFFLINE_PATHS.map((path) => storeFile(cache, path)));
}

async function storeFile(cache: Cache, path: string): Promise<void> {
	const url = new URL(path, self.registration.scope);
	const response = await fetch(url, { cache: 'no-cache' });
	if (!response.ok) {
		throw new Error(`Offline file ${url.pathname} answered ${response.status}, not 200`);
	}
	await cache.put(url, response.redirected ? await unredirected(response) : response);
}

/** Copy a response that followed a redirect, since a browser refuses one for a page load. */
async function unredirected(response: Response): Promise<Response> {
	const { status, statusText, headers } = response;
	return new Response(await response.blob(), { status, statusText, headers });
}

async function deleteOldCaches(): Promise<void> {
	const names = await caches.keys();
	await Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name)));
}

async function answer(request: Request, route: CacheRoute): Promise<Response> {
	const cache = await caches.open(CACHE);
	const stored = await cache.match(new URL(route.path, self.registration.scope));
	if (stored === undefined) return fetch(request);
	return route.strategy === 'cache-first' ? stored : networkOr(request, stored);
}

/** Answer from the network, or with the stored copy when the network fails or keeps the page waiting. */
async function networkOr(request: Request, stored: Response): Promise<Response> {
	const network = fetch(request);
	// The network may still fail after the stored copy has answered, and nobody is waiting on it then.
	network.catch(() => undefined);
	const wait = new Promise<null>((resolve) => setTimeout(() => resolve(null), NETWORK_WAIT_MS));
	try {
		return (await Promise.race([network, wait])) ?? stored;
	} catch {
		return stored;
	}
}
