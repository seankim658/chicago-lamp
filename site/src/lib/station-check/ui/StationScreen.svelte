<script lang="ts">
	import type { Station } from '../platform-list.ts';
	import { searchStations, stationLines } from '../stations.ts';
	import LineName from './LineName.svelte';

	let {
		stations,
		lastStationId,
		onChoose
	}: {
		stations: readonly Station[];
		lastStationId: string | null;
		onChoose: (stationId: string) => void;
	} = $props();

	let query = $state('');

	const lastStation = $derived(stations.find((station) => station.stationId === lastStationId));
	const matches = $derived(searchStations(stations, query));
	const listHeading = $derived(query.trim() === '' ? 'All stations' : `Matching “${query.trim()}”`);
</script>

{#snippet stationButton(station: Station)}
	<li>
		<button
			type="button"
			onclick={() => onChoose(station.stationId)}
			class="flex h-full w-full flex-col gap-1.5 border border-line-default bg-surface-raised px-3.5 py-3 text-left hover:border-line-strong"
		>
			<span class="text-[17px] font-semibold">{station.name}</span>
			<span class="flex flex-wrap gap-x-3 gap-y-1 text-sm text-ink-secondary">
				{#each stationLines(station) as line (line.routeId)}
					<LineName {line} />
				{/each}
			</span>
		</button>
	</li>
{/snippet}

<div class="flex flex-1 flex-col gap-4">
	<h1 class="text-3xl leading-tight lg:text-4xl">Which station are you at?</h1>
	<div class="flex flex-col gap-1.5 lg:max-w-md">
		<label for="station-search" class="text-sm font-medium text-ink-secondary">
			Search stations
		</label>
		<input
			id="station-search"
			type="search"
			bind:value={query}
			autocomplete="off"
			class="h-12 border border-line-strong bg-surface-raised px-3 text-base focus:border-accent focus:outline-none"
		/>
	</div>

	{#if lastStation && query.trim() === ''}
		<section aria-labelledby="last-used" class="flex flex-col gap-2">
			<h2 id="last-used" class="font-sans! text-xs tracking-wider text-ink-secondary uppercase">
				Last used
			</h2>
			<ul class="flex flex-col gap-2.5 lg:grid lg:grid-cols-3">
				{@render stationButton(lastStation)}
			</ul>
		</section>
	{/if}

	<section aria-labelledby="station-list" class="flex flex-col gap-2">
		<h2 id="station-list" class="font-sans! text-xs tracking-wider text-ink-secondary uppercase">
			{listHeading}
		</h2>
		{#if matches.length === 0}
			<p class="text-ink-secondary">No station has that name.</p>
		{:else}
			<ul class="flex flex-col gap-2.5 lg:grid lg:grid-cols-3">
				{#each matches as station (station.stationId)}
					{@render stationButton(station)}
				{/each}
			</ul>
		{/if}
	</section>

	<div class="flex-1"></div>
	<p class="text-sm text-ink-secondary">
		Stations come from the schedule CTA published when this site was last built.
	</p>
</div>
