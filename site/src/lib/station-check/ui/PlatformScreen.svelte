<script lang="ts">
	import type { Station } from '../platform-list.ts';
	import { destinationsText } from '../stations.ts';
	import LineName from './LineName.svelte';

	let {
		station,
		chosenStopId,
		onChoose,
		onChangeStation
	}: {
		station: Station;
		chosenStopId: string | null;
		onChoose: (stopId: string) => void;
		onChangeStation: () => void;
	} = $props();
</script>

<div class="flex flex-1 flex-col gap-4">
	<button
		type="button"
		onclick={onChangeStation}
		class="flex min-h-11 items-center self-start font-medium text-accent hover:text-accent-hover"
	>
		{station.name} · change
	</button>
	<h1 class="text-3xl leading-tight">Which platform?</h1>
	<p class="text-ink-secondary">Pick the one whose trains match the signs where you're standing.</p>

	<ul class="flex flex-col gap-2.5" aria-label="Platforms">
		{#each station.platforms as platform (platform.stopId)}
			<li>
				<button
					type="button"
					onclick={() => onChoose(platform.stopId)}
					aria-pressed={platform.stopId === chosenStopId}
					class="flex w-full flex-col gap-1.5 border border-line-default bg-surface-raised px-3.5 py-3 text-left hover:border-line-strong aria-pressed:border-accent"
				>
					{#if platform.label}
						<span class="text-[13px] font-semibold tracking-wide text-ink-secondary uppercase">
							{platform.label}
						</span>
					{/if}
					{#each platform.lines as { line, destinations } (line.routeId)}
						<span class="leading-snug">
							<span class="font-semibold"><LineName {line} /></span>
							{#if destinations.length > 0}
								to {destinationsText(destinations)}
							{/if}
						</span>
					{/each}
				</button>
			</li>
		{/each}
	</ul>

	<div class="flex-1"></div>
	<p class="text-sm text-ink-secondary">
		Where a platform has one line, every train you record gets that line. Where it has several, you
		can say which line each train was.
	</p>
</div>
