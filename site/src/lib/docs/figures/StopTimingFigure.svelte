<script lang="ts">
	/**
	 * How one stop gets its time: a chart of made-up pings near a stop, with
	 * one tab for each way a time is found. The chart is drawn twice, once for
	 * phones and once for wider screens, and the page shows one of them.
	 */
	import { COMPACT, WIDE } from './chart-layout.ts';
	import { EXAMPLES, readout } from './stop-timing-examples.ts';
	import StopTimingChart from './StopTimingChart.svelte';

	let selectedId = $state(EXAMPLES[0].id);

	const example = $derived(EXAMPLES.find((item) => item.id === selectedId) ?? EXAMPLES[0]);
	const cells = $derived(readout(example.result));
</script>

<figure
	class="docs-figure my-10 border-t border-b border-t-ink-primary border-b-line-subtle pt-5 pb-4 sm:pt-6"
>
	<figcaption>
		<span
			class="block font-serif text-xl leading-snug font-semibold text-ink-primary sm:text-[1.375rem]"
		>
			How one stop gets its time
		</span>
		<span class="mt-1.5 block text-sm leading-normal text-ink-secondary">
			Each dot is a ping. The shaded band reaches 100 feet either side of the stop.
		</span>
	</figcaption>

	<div
		role="group"
		aria-label="Example"
		class="mt-4 grid grid-cols-3 gap-0.5 rounded-full bg-surface-sunken p-0.75 sm:inline-flex"
	>
		{#each EXAMPLES as item (item.id)}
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
			A ping
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<circle cx="6" cy="6" r="5.5" class="fill-accent" />
			</svg>
			A ping that sets the time
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<circle cx="6" cy="6" r="4.5" stroke-width="2" class="fill-surface-page stroke-accent" />
			</svg>
			A worked-out time
		</li>
		<li class="flex items-center gap-1.5">
			<span aria-hidden="true" class="block h-2.5 w-4.5 border border-line-default bg-line-subtle"
			></span>
			Within 100 feet of the stop
		</li>
	</ul>

	<div class="mt-3 max-w-[26rem] md:hidden">
		<StopTimingChart layout={COMPACT} {example} />
	</div>
	<div class="mt-3 hidden md:block">
		<StopTimingChart layout={WIDE} {example} />
	</div>

	<dl
		aria-live="polite"
		class="mt-4 grid grid-cols-2 gap-x-4 gap-y-3.5 border-t border-line-subtle pt-3.5 sm:grid-cols-4"
	>
		{#each cells as cell (cell.label)}
			<div>
				<dt class="text-[0.6875rem] font-semibold tracking-wider text-ink-muted uppercase">
					{cell.label}
				</dt>
				{#if cell.value === null}
					<dd class="mt-1 font-mono text-base leading-7 text-ink-muted">null</dd>
				{:else if cell.code}
					<dd class="mt-1 font-mono text-base leading-7 text-ink-primary">{cell.value}</dd>
				{:else}
					<dd class="mt-1 font-serif text-2xl leading-7 font-semibold text-ink-primary">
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
