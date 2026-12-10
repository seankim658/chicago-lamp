<script lang="ts">
	/**
	 * When Bus Tracker's position is wrong: a chart of a made-up pass by one
	 * stop, with the pings Bus Tracker sent and the path the bus really took,
	 * and one tab each for a position jump and a frozen position. The chart is
	 * drawn twice, once for phones and once for wider screens, and the page
	 * shows one of them.
	 */
	import { LIMIT_EXAMPLES, limitReadout } from './limit-examples.ts';
	import { LIMIT_COMPACT, LIMIT_WIDE } from './limit-chart-layout.ts';
	import LimitChart from './LimitChart.svelte';

	let selectedId = $state(LIMIT_EXAMPLES[0].id);

	const example = $derived(
		LIMIT_EXAMPLES.find((item) => item.id === selectedId) ?? LIMIT_EXAMPLES[0]
	);
	const cells = $derived(limitReadout(example));
</script>

<figure
	class="not-prose my-10 border-t border-b border-t-ink-primary border-b-line-subtle pt-5 pb-4 sm:pt-6"
>
	<figcaption>
		<span
			class="block font-serif text-xl leading-snug font-semibold text-ink-primary sm:text-[1.375rem]"
		>
			When Bus Tracker's position is wrong
		</span>
		<span class="mt-1.5 block text-sm leading-normal text-ink-secondary">
			The dots are where Bus Tracker said the bus was. The dashed line is where it really was.
		</span>
	</figcaption>

	<div
		role="group"
		aria-label="Example"
		class="mt-4 grid grid-cols-2 gap-0.5 rounded-full bg-surface-sunken p-0.75 sm:inline-flex"
	>
		{#each LIMIT_EXAMPLES as item (item.id)}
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
			<svg aria-hidden="true" width="10" height="10" viewBox="0 0 10 10">
				<circle cx="5" cy="5" r="4.5" class="fill-accent" />
			</svg>
			A ping near the stop
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="18" height="10" viewBox="0 0 18 10">
				<line
					x1="0"
					y1="5"
					x2="18"
					y2="5"
					stroke-width="2"
					stroke-dasharray="5 3"
					class="stroke-line-strong"
				/>
			</svg>
			Where the bus really was
		</li>
	</ul>

	<div class="mt-3 max-w-[26rem] md:hidden">
		<LimitChart layout={LIMIT_COMPACT} {example} />
	</div>
	<div class="mt-3 hidden md:block">
		<LimitChart layout={LIMIT_WIDE} {example} />
	</div>

	<dl
		aria-live="polite"
		class="mt-4 grid grid-cols-2 gap-x-4 gap-y-3.5 border-t border-line-subtle pt-3.5 sm:grid-cols-3"
	>
		{#each cells as cell (cell.label)}
			<div>
				<dt class="text-[0.6875rem] font-semibold tracking-wider text-ink-muted uppercase">
					{cell.label}
				</dt>
				<dd class="mt-1 font-serif text-2xl leading-7 font-semibold text-ink-primary">
					{cell.value}
				</dd>
			</div>
		{/each}
	</dl>
	<p class="mt-3.5 text-xs text-ink-muted">
		Made-up pings, drawn to show the limit. Not measured data.
	</p>
</figure>
