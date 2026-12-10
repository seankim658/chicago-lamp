<script lang="ts">
	/**
	 * Where one journey ends and the next begins: a chart of one bus's made-up
	 * pings under one trip ID, with one tab each for a restart, a GPS error, a
	 * long wait and a turn. The chart is drawn twice, once for phones and once
	 * for wider screens, and the page shows one of them.
	 */
	import { JOURNEY_EXAMPLES, readout } from './journey-examples.ts';
	import { JOURNEY_COMPACT, JOURNEY_WIDE } from './journey-chart-layout.ts';
	import JourneyChart from './JourneyChart.svelte';

	let selectedId = $state(JOURNEY_EXAMPLES[0].id);

	const example = $derived(
		JOURNEY_EXAMPLES.find((item) => item.id === selectedId) ?? JOURNEY_EXAMPLES[0]
	);
	const cells = $derived(readout(example));
</script>

<figure
	class="not-prose my-10 border-t border-b border-t-ink-primary border-b-line-subtle pt-5 pb-4 sm:pt-6"
>
	<figcaption>
		<span
			class="block font-serif text-xl leading-snug font-semibold text-ink-primary sm:text-[1.375rem]"
		>
			Where one journey ends and the next begins
		</span>
		<span class="mt-1.5 block text-sm leading-normal text-ink-secondary">
			Each dot is a ping from one bus, all under one trip ID.
		</span>
	</figcaption>

	<div
		role="group"
		aria-label="Example"
		class="mt-4 grid grid-cols-2 gap-0.5 rounded-[1.375rem] bg-surface-sunken p-0.75 min-[22rem]:grid-cols-4 min-[22rem]:rounded-full sm:inline-flex"
	>
		{#each JOURNEY_EXAMPLES as item (item.id)}
			<button
				type="button"
				aria-pressed={item.id === selectedId}
				onclick={() => (selectedId = item.id)}
				class={[
					'min-h-10 cursor-pointer rounded-full px-1 text-[0.8125rem] whitespace-nowrap sm:px-4 sm:text-sm',
					item.id === selectedId
						? 'bg-surface-raised font-medium text-ink-primary shadow-sm'
						: 'text-ink-secondary hover:text-ink-primary'
				]}
			>
				<span class="sm:hidden">{item.shortLabel}</span>
				<span class="hidden sm:inline">{item.label}</span>
			</button>
		{/each}
	</div>

	<ul
		aria-label="Key"
		class="mt-4 flex flex-wrap gap-x-4.5 gap-y-2 text-[0.8125rem] leading-snug text-ink-secondary"
	>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="10" height="10" viewBox="0 0 10 10">
				<circle cx="5" cy="5" r="4.5" class="fill-ink-primary" />
			</svg>
			A ping, first journey
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<circle cx="6" cy="6" r="5.5" class="fill-accent" />
			</svg>
			A ping, next journey
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="10" height="10" viewBox="0 0 10 10">
				<circle
					cx="5"
					cy="5"
					r="4"
					stroke-width="1.5"
					class="fill-surface-page stroke-ink-primary"
				/>
			</svg>
			A ping left out at step 3
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="8" height="14" viewBox="0 0 8 14">
				<line
					x1="4"
					y1="0"
					x2="4"
					y2="14"
					stroke-width="1.5"
					stroke-dasharray="3 2"
					class="stroke-accent"
				/>
			</svg>
			Where a new journey starts
		</li>
	</ul>

	<div class="mt-3 max-w-[26rem] md:hidden">
		<JourneyChart layout={JOURNEY_COMPACT} {example} />
	</div>
	<div class="mt-3 hidden md:block">
		<JourneyChart layout={JOURNEY_WIDE} {example} />
	</div>

	<dl
		aria-live="polite"
		class="mt-4 grid grid-cols-2 gap-x-4 gap-y-3.5 border-t border-line-subtle pt-3.5 sm:grid-cols-[7rem_9rem_minmax(0,1fr)]"
	>
		{#each cells as cell (cell.label)}
			<div class={cell.figure ? '' : 'col-span-2 sm:col-span-1'}>
				<dt class="text-[0.6875rem] font-semibold tracking-wider text-ink-muted uppercase">
					{cell.label}
				</dt>
				{#if cell.value === null}
					<dd class="mt-1 font-mono text-base leading-7 text-ink-muted">none</dd>
				{:else if cell.figure}
					<dd class="mt-1 font-serif text-2xl leading-7 font-semibold text-ink-primary">
						{cell.value}
					</dd>
				{:else}
					<dd class="mt-1 pt-0.75 text-[0.9375rem] leading-snug text-ink-primary">
						{cell.value}
					</dd>
				{/if}
			</div>
		{/each}
	</dl>
	<p class="mt-3.5 text-xs text-ink-muted">
		Made-up pings, drawn to show the rule. Not measured data.
	</p>
</figure>
