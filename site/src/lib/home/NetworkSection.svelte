<script lang="ts">
	/**
	 * The home page's map of the network, with what it shows beside it.
	 *
	 * The map is fetched once the page loads, since the build draws it from
	 * CTA's schedule and may have none. Its space is held while it loads, and
	 * without a map the whole section goes, since its words describe the map.
	 */
	import { onMount } from 'svelte';
	import { BuiltFile } from './built-file.svelte.ts';
	import RouteMap from './RouteMap.svelte';
	import { parseRouteMap } from './route-map.ts';

	const map = new BuiltFile('/map.json', parseRouteMap);

	onMount(() => map.load());
</script>

{#if !map.missing}
	<section aria-labelledby="map-title" class="overflow-hidden bg-surface-sunken">
		<div
			class="mx-auto flex max-w-[82.5rem] flex-col gap-10 px-6 py-16 sm:px-12 sm:py-22 lg:flex-row lg:justify-between lg:gap-18"
		>
			<div class="relative z-10 max-w-[27.5rem]">
				<h2 id="map-title" class="text-5xl leading-[0.95] sm:text-6xl lg:text-7xl">Network map</h2>
				<p class="mt-6">
					Shows the 'L' lines, bus routes and bus stops in CTA's schedule. Grey lines are bus
					routes, and wider lines have more weekday trips. Dots are bus stops. Bus and train
					positions are polled every 30 seconds.
				</p>
				<p class="mt-4">
					The Yellow Line has no arrival data. CTA's feed drops its trains before they reach most
					stations.
				</p>
			</div>
			<div class={['w-full max-w-[45rem]', map.content === null && 'aspect-2/3']}>
				{#if map.content}
					<RouteMap routeMap={map.content} />
				{/if}
			</div>
		</div>
	</section>
{/if}
