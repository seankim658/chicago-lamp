<script lang="ts">
	/** Recorded trains, newest first. Deleting one asks once in its row, so a stray tap loses nothing. */
	import type { RecordingRow } from '../recording-view.ts';
	import LineName from '#lib/ui/LineName.svelte';

	let {
		rows,
		onRemove
	}: {
		rows: readonly RecordingRow[];
		onRemove: (observationId: string) => void;
	} = $props();

	let confirming = $state<string | null>(null);
</script>

<ul aria-label="Recorded trains" class="flex flex-col">
	{#each rows as row (row.observationId)}
		<li class="flex min-h-14 flex-wrap items-center gap-x-3 border-t border-line-default">
			<span class="w-26 flex-none font-semibold tabular-nums">{row.time}</span>
			{#if confirming === row.observationId}
				<span class="min-w-32 flex-1 py-1.5 text-[15px] leading-snug font-medium">
					Delete this train?
				</span>
				<span class="ml-auto flex flex-none gap-1">
					<button
						type="button"
						onclick={() => onRemove(row.observationId)}
						class="min-h-11 px-2 text-[15px] font-semibold text-feedback-error"
					>
						Delete
					</button>
					<button
						type="button"
						onclick={() => (confirming = null)}
						class="min-h-11 px-2 text-[15px] text-ink-secondary"
					>
						Keep
					</button>
				</span>
			{:else}
				<span class="flex min-w-0 flex-1 flex-col gap-0.5 py-1.5 break-words">
					<span class="text-[15px] leading-snug">{row.place}</span>
					{#if row.lineMissing}
						<span class="text-[13px] text-ink-secondary">Line not given</span>
					{:else if row.line}
						<span class="text-[13px] text-ink-secondary">
							<LineName name={row.line.name} color={row.line.color} />
						</span>
					{/if}
				</span>
				<button
					type="button"
					aria-label="Delete the train at {row.time}"
					onclick={() => (confirming = row.observationId)}
					class="flex size-11 flex-none items-center justify-center text-ink-secondary hover:text-ink-primary"
				>
					<svg
						aria-hidden="true"
						viewBox="0 0 18 18"
						class="size-4.5 fill-none stroke-current stroke-[1.6]"
					>
						<path d="M3.5 5h11M7 5V3.5h4V5M5 5l.7 9.5h6.6L13 5" />
					</svg>
				</button>
			{/if}
		</li>
	{/each}
</ul>
