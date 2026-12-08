<script lang="ts">
	/**
	 * The home page's backdrop of every 'L' line, bus route and bus stop.
	 *
	 * The map is fetched once the page loads, since the build draws it from
	 * CTA's schedule and may have none. Without one, nothing is shown. The view
	 * is zoomed in on the network and framed by whatever box holds it, with the
	 * Loop at the same place in the box at every size. The map draws past the
	 * box, so whatever holds it decides where it is cut off.
	 */
	import { onMount } from 'svelte';
	import { framedViewBox, parseRouteMap, type Framing, type RouteMap } from './route-map.ts';

	// The build may not write the file, so it can't be named as a typed static asset.
	// The site is served from the domain root.
	const MAP_URL = '/map.json';
	// The zoom shows about 1,200 map units across, which fills a 1,320 pixel column at 1080p.
	const FRAMING: Framing = { zoom: 1.365, loopAcross: 0.85 };

	let routeMap = $state<RouteMap | null>(null);
	let width = $state(0);
	let height = $state(0);

	const viewBox = $derived(
		routeMap && width > 0 && height > 0 ? framedViewBox(routeMap, { width, height }, FRAMING) : null
	);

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

<div class="frame" bind:clientWidth={width} bind:clientHeight={height}>
	{#if routeMap && viewBox}
		<svg class="route-map" {viewBox} preserveAspectRatio="xMidYMid slice" aria-hidden="true">
			<path class="stops" d={routeMap.stops} />
			<g class="buses">
				{#each routeMap.bus as band, index (index)}
					<path class="bus band-{index}" d={band} />
				{/each}
			</g>
			<path class="rail" d={routeMap.rail} />
		</svg>
	{/if}
</div>

<style>
	.frame {
		width: 100%;
		height: 100%;
	}

	.route-map {
		display: block;
		overflow: visible;
		width: 100%;
		height: 100%;
		animation: fade-in 0.8s ease-out both;
	}

	/* Widths are in rem, so lines grow with the page's type on large screens. */
	path {
		fill: none;
		stroke-linecap: round;
		stroke-linejoin: round;
		vector-effect: non-scaling-stroke;
	}

	.stops {
		stroke: var(--color-ink-primary);
		stroke-opacity: 0.45;
		stroke-width: 0.1rem;
		opacity: 0.5;
	}

	.buses {
		opacity: 0.7;
	}

	.bus {
		stroke: var(--color-ink-primary);
		stroke-width: 0.047rem;
		stroke-opacity: 0.2;
	}

	/* Busier routes are drawn wider and darker. */
	.band-0 {
		stroke-width: 0.025rem;
		stroke-opacity: 0.1;
	}
	.band-1 {
		stroke-width: 0.044rem;
		stroke-opacity: 0.16;
	}
	.band-2 {
		stroke-width: 0.069rem;
		stroke-opacity: 0.24;
	}
	.band-3 {
		stroke-width: 0.106rem;
		stroke-opacity: 0.34;
	}
	.band-4 {
		stroke-width: 0.1625rem;
		stroke-opacity: 0.46;
	}

	.rail {
		stroke: var(--color-accent);
		stroke-width: 0.156rem;
		opacity: 0.65;
	}

	/* Thin grey lines fade on a dark page, so they are drawn a little stronger there. */
	:global(:root[data-theme='dark']) .stops {
		opacity: 0.6;
	}

	:global(:root[data-theme='dark']) .buses {
		opacity: 0.84;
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
