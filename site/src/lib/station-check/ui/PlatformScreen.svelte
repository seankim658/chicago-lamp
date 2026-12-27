<script lang="ts">
	import { untrack } from 'svelte';
	import type { Station } from '../platform-list.ts';
	import { destinationsText } from '../stations.ts';
	import LineName from '#lib/ui/LineName.svelte';
	import StationBox from './StationBox.svelte';

	let {
		station,
		chosenStopIds,
		onChoose,
		onChangeStation
	}: {
		station: Station;
		chosenStopIds: readonly string[];
		onChoose: (stopIds: string[]) => void;
		onChangeStation: () => void;
	} = $props();

	// Start from the saved choice, in the station's own order. Later ticks are the observer's own,
	// so the saved choice isn't read again. The page shows a new copy of this screen for each station.
	let chosen = $state(
		untrack(() =>
			station.platforms
				.map((platform) => platform.stopId)
				.filter((stopId) => chosenStopIds.includes(stopId))
		)
	);

	const buttonText = $derived(
		chosen.length === 0
			? 'Choose a platform'
			: `Record at ${chosen.length} ${chosen.length === 1 ? 'platform' : 'platforms'}`
	);
</script>

<div class="flex flex-1 flex-col gap-4 lg:max-w-xl">
	<StationBox name={station.name} changeLabel="Change station" onChange={onChangeStation} />
	<h1 class="mt-1 text-3xl leading-tight lg:text-4xl">Which platforms can you see?</h1>
	<p class="text-ink-secondary">Pick each platform where you can watch trains stop. One is fine.</p>

	<fieldset class="flex flex-col gap-2.5">
		<legend class="sr-only">Platforms</legend>
		{#each station.platforms as platform (platform.stopId)}
			<label
				class="flex cursor-pointer items-center gap-3.5 border-2 border-line-default bg-surface-raised px-3.5 py-3.5 hover:border-line-strong has-checked:border-accent"
			>
				<input
					type="checkbox"
					value={platform.stopId}
					bind:group={chosen}
					class="size-5.5 flex-none accent-accent"
				/>
				<span class="flex flex-col gap-1">
					{#if platform.label}
						<span class="text-[13px] font-semibold text-ink-secondary">
							{platform.label}
						</span>
					{/if}
					{#each platform.lines as { line, destinations } (line.routeId)}
						<span class="text-[17px] leading-snug">
							<span class="font-semibold"><LineName name={line.name} color={line.color} /></span>
							{#if destinations.length > 0}
								to {destinationsText(destinations)}
							{/if}
						</span>
					{/each}
				</span>
			</label>
		{/each}
	</fieldset>

	<div class="flex-1"></div>
	<p class="text-sm text-ink-secondary">
		With more than one platform, the next screen has a button for each. Tap the one the train
		stopped at.
	</p>
	<button
		type="button"
		disabled={chosen.length === 0}
		onclick={() => onChoose(chosen)}
		class="h-14 bg-action text-[17px] font-semibold text-action-ink hover:bg-action-hover disabled:cursor-not-allowed disabled:opacity-50"
	>
		{buttonText}
	</button>
</div>
