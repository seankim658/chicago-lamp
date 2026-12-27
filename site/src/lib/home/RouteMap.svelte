<script lang="ts">
	/**
	 * Every 'L' line, bus route and bus stop, beside Lake Michigan.
	 *
	 * The lake draws past the map's own box to fill whatever holds it, so the
	 * holder decides where the water is cut off.
	 */
	import LineName from '#lib/ui/LineName.svelte';
	import { LAKE_MICHIGAN } from './lake-michigan.ts';
	import { namePoint, nudge, type RailLine, type RouteMap } from './route-map.ts';

	let { routeMap }: { routeMap: RouteMap } = $props();

	const frame = $derived(routeMap.frame);

	function nameStyle(line: RailLine): string {
		const [x, y] = namePoint(line);
		const left = ((x - frame.left) / frame.width) * 100;
		const top = ((y - frame.top) / frame.height) * 100;
		return `left: ${left}%; top: ${top}%`;
	}
</script>

<div class="route-map relative" style:aspect-ratio="{frame.width} / {frame.height}">
	<svg
		class="block size-full overflow-visible"
		viewBox="{frame.left} {frame.top} {frame.width} {frame.height}"
		aria-hidden="true"
	>
		<path class="lake" d={LAKE_MICHIGAN} />
		<path class="stops" d={routeMap.stops} />
		{#each routeMap.bus as band, index (index)}
			<path class="bus band-{index}" d={band} />
		{/each}
		{#each routeMap.rail as line (line.routeId)}
			<path class="rail-edge" d={line.path} transform="translate({nudge(line).join(' ')})" />
		{/each}
		{#each routeMap.rail as line (line.routeId)}
			<path
				class="rail"
				d={line.path}
				stroke={line.color}
				transform="translate({nudge(line).join(' ')})"
			/>
		{/each}
	</svg>
	<ul aria-label="'L' lines" class="text-xs font-semibold sm:text-sm">
		{#each routeMap.rail as line (line.routeId)}
			<li class="absolute bg-surface-page px-1.5 py-0.5 whitespace-nowrap" style={nameStyle(line)}>
				<LineName name="{line.name} Line" color={line.color} />
			</li>
		{/each}
	</ul>
</div>

<style>
	.lake {
		fill: var(--color-map-lake);
	}

	/* Widths are in map units, so the map keeps its look at every size. */
	path:not(.lake) {
		fill: none;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	.stops,
	.bus {
		stroke: var(--color-ink-primary);
	}

	.stops {
		stroke-opacity: 0.3;
		stroke-width: 4;
	}

	/* Busier routes are drawn wider and darker. */
	.band-0 {
		stroke-width: 1.2;
		stroke-opacity: 0.16;
	}
	.band-1 {
		stroke-width: 1.8;
		stroke-opacity: 0.2;
	}
	.band-2 {
		stroke-width: 2.6;
		stroke-opacity: 0.26;
	}
	.band-3 {
		stroke-width: 3.6;
		stroke-opacity: 0.32;
	}
	.band-4 {
		stroke-width: 5;
		stroke-opacity: 0.4;
	}

	/* An edge round the lines keeps the palest and darkest of them clear of the ground. */
	.rail-edge {
		stroke: var(--color-swatch-ring);
		stroke-width: 14;
	}

	/* The colour is an attribute, so this only shows for a line whose schedule gives none. */
	.rail {
		stroke-width: 9;
	}
	.rail:not([stroke]) {
		stroke: var(--color-ink-secondary);
	}
</style>
