<script lang="ts">
	/**
	 * The home page's map of the network, with what it shows beside it.
	 *
	 * The map is fetched once the page loads, since the build draws it from
	 * CTA's schedule and may have none. Its space is held while it loads, and
	 * without a map the whole section goes, since its words describe the map.
	 */
	import { onMount } from 'svelte';
	import RouteMap from './RouteMap.svelte';
	import { parseRouteMap, type RouteMap as RouteMapData } from './route-map.ts';

	// The build may not write the file, so it can't be named as a typed static asset.
	// The site is served from the domain root.
	const MAP_URL = '/map.json';

	let routeMap = $state<RouteMapData | null>(null);
	let missing = $state(false);

	onMount(() => {
		const controller = new AbortController();
		showMap(controller.signal);
		return () => controller.abort();
	});

	async function showMap(signal: AbortSignal): Promise<void> {
		try {
			routeMap = await fetchMap(signal);
			missing = routeMap === null;
		} catch (error) {
			if (!signal.aborted) {
				missing = true;
				console.warn('The home page map could not be loaded.', error);
			}
		}
	}

	async function fetchMap(signal: AbortSignal): Promise<RouteMapData | null> {
		const response = await fetch(MAP_URL, { signal });
		return response.ok ? parseRouteMap(await response.json()) : null;
	}
</script>

{#if !missing}
	<section aria-labelledby="map-title" class="overflow-hidden bg-surface-sunken">
		<div
			class="mx-auto flex max-w-[82.5rem] flex-col gap-10 px-6 py-16 sm:px-12 sm:py-22 lg:flex-row lg:justify-between lg:gap-18"
		>
			<div class="relative z-10 max-w-[27.5rem]">
				<h2 id="map-title" class="text-5xl leading-[0.95] sm:text-6xl lg:text-7xl">
					The whole city, bus and rail
				</h2>
				<p class="mt-6">
					Buses and trains are asked for their positions every 30 seconds, around the clock. The
					grey lines are bus routes, wider where more buses run, and the dots are bus stops.
				</p>
				<p class="mt-4">
					The Yellow Line has no arrivals yet, because CTA's feed drops its trains before they reach
					most stations.
				</p>
			</div>
			<div class={['w-full max-w-[45rem]', routeMap === null && 'aspect-2/3']}>
				{#if routeMap}
					<RouteMap {routeMap} />
				{/if}
			</div>
		</div>
	</section>
{/if}
