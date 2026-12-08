<script lang="ts">
	/**
	 * The home page's backdrop of every 'L' line, bus route and bus stop.
	 *
	 * The map is fetched once the page loads, since the build draws it from
	 * CTA's schedule and may have none. Without one, nothing is shown.
	 */
	import { onMount } from 'svelte';
	import { parseRouteMap, type RouteMap } from './route-map.ts';

	// The build may not write the file, so it can't be named as a typed static asset.
	// The site is served from the domain root.
	const MAP_URL = '/map.json';

	let routeMap = $state<RouteMap | null>(null);

	onMount(() => {
		const controller = new AbortController();
		loadMap(controller.signal);
		return () => controller.abort();
	});

	async function loadMap(signal: AbortSignal): Promise<void> {
		try {
			const response = await fetch(MAP_URL, { signal });
			routeMap = response.ok ? parseRouteMap(await response.json()) : null;
		} catch (error) {
			if (!signal.aborted) {
				console.warn('The home page map could not be loaded.', error);
			}
		}
	}
</script>

{#if routeMap}
	<svg
		class="route-map"
		viewBox={routeMap.viewBox}
		preserveAspectRatio="xMidYMid slice"
		aria-hidden="true"
	>
		<path class="stops" d={routeMap.stops} />
		<g class="buses">
			{#each routeMap.bus as band, index (index)}
				<path class="bus band-{index}" d={band} />
			{/each}
		</g>
		<path class="rail" d={routeMap.rail} />
	</svg>
{/if}

<style>
	.route-map {
		display: block;
		width: 100%;
		height: 100%;
		animation: fade-in 0.8s ease-out both;
	}

	path {
		fill: none;
		stroke-linecap: round;
		stroke-linejoin: round;
		vector-effect: non-scaling-stroke;
	}

	.stops {
		stroke: var(--color-ink-primary);
		stroke-opacity: 0.45;
		stroke-width: 1.6;
		opacity: 0.5;
	}

	.buses {
		opacity: 0.8;
	}

	.bus {
		stroke: var(--color-ink-primary);
		stroke-width: 0.75;
		stroke-opacity: 0.2;
	}

	/* Busier routes are drawn wider and darker. */
	.band-0 {
		stroke-width: 0.4;
		stroke-opacity: 0.1;
	}
	.band-1 {
		stroke-width: 0.7;
		stroke-opacity: 0.16;
	}
	.band-2 {
		stroke-width: 1.1;
		stroke-opacity: 0.24;
	}
	.band-3 {
		stroke-width: 1.7;
		stroke-opacity: 0.34;
	}
	.band-4 {
		stroke-width: 2.6;
		stroke-opacity: 0.46;
	}

	.rail {
		stroke: var(--color-accent);
		stroke-width: 2.5;
		opacity: 0.75;
	}

	/* Thin grey lines fade on a dark page, so they are drawn a little stronger there. */
	:global(:root[data-theme='dark']) .stops {
		opacity: 0.6;
	}

	:global(:root[data-theme='dark']) .buses {
		opacity: 0.96;
	}

	@keyframes fade-in {
		from {
			opacity: 0;
		}
	}

	@media (prefers-reduced-motion: reduce) {
		.route-map {
			animation: none;
		}
	}
</style>
