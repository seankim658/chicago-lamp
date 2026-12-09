<script lang="ts" module>
	export const STEPS = ['Agree', 'Station', 'Platforms', 'Record', 'Send'] as const;
	export type Step = (typeof STEPS)[number];
</script>

<script lang="ts">
	/** The recording steps, with the ones done ticked, shown beside the page on wide screens. */
	let { current }: { current: Step } = $props();

	const currentIndex = $derived(STEPS.indexOf(current));
</script>

<nav aria-label="Steps">
	<ol class="flex flex-col gap-1">
		{#each STEPS as step, index (step)}
			{@const done = index < currentIndex}
			{@const isCurrent = index === currentIndex}
			<li
				aria-current={isCurrent ? 'step' : undefined}
				class={[
					'flex items-center gap-3 py-1.5 text-[15px]',
					isCurrent ? 'font-semibold text-ink-primary' : 'text-ink-secondary'
				]}
			>
				<span
					aria-hidden="true"
					class={[
						'flex size-6.5 flex-none items-center justify-center text-[13px]',
						done && 'bg-surface-sunken text-feedback-success',
						isCurrent && 'bg-accent font-semibold text-accent-ink',
						!done && !isCurrent && 'border border-line-strong'
					]}
				>
					{#if done}
						<svg
							viewBox="0 0 14 14"
							class="size-3.5 fill-none stroke-current stroke-2"
							stroke-linecap="round"
						>
							<path d="M2.5 7.5l3 3 6-7" />
						</svg>
					{:else}
						{index + 1}
					{/if}
				</span>
				{step}
				{#if done}<span class="sr-only">(done)</span>{/if}
			</li>
		{/each}
	</ol>
</nav>
