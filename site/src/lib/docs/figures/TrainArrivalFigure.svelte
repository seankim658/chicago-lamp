<script lang="ts">
	/**
	 * How a train's arrival is timed: a chart of made-up reports, each at the
	 * station Train Tracker names next, with one tab each for an ordinary
	 * arrival, a gap too long to time, a flicker, and a run that goes back over
	 * its stations. The chart is drawn twice, once for phones and once for wider
	 * screens, and the page shows one.
	 */
	import { clock } from './stop-timing.ts';
	import { TRAIN_EXAMPLES } from './train-arrival-examples.ts';
	import { TRAIN_COMPACT, TRAIN_WIDE } from './train-chart-layout.ts';
	import TrainArrivalChart from './TrainArrivalChart.svelte';

	let selectedId = $state(TRAIN_EXAMPLES[0].id);

	const example = $derived(
		TRAIN_EXAMPLES.find((item) => item.id === selectedId) ?? TRAIN_EXAMPLES[0]
	);
</script>

<figure
	class="not-prose my-10 border-t border-b border-t-ink-primary border-b-line-subtle pt-5 pb-4 sm:pt-6"
>
	<figcaption>
		<span
			class="block font-serif text-xl leading-snug font-semibold text-ink-primary sm:text-[1.375rem]"
		>
			How a train's arrival is timed
		</span>
		<span class="mt-1.5 block text-sm leading-normal text-ink-secondary">
			Each dot is a report, placed at the station Train Tracker says the train is heading for.
		</span>
	</figcaption>

	<div
		role="group"
		aria-label="Example"
		class="mt-4 grid grid-cols-2 gap-0.5 rounded-[1.375rem] bg-surface-sunken p-0.75 min-[22rem]:grid-cols-4 min-[22rem]:rounded-full sm:inline-flex"
	>
		{#each TRAIN_EXAMPLES as item (item.id)}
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
			A report
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<circle cx="6" cy="6" r="5.5" class="fill-accent" />
			</svg>
			Reports either side of a timed change
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<circle cx="6" cy="6" r="4.5" stroke-width="2" class="fill-surface-page stroke-accent" />
			</svg>
			An arrival, halfway between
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
			A flicker
		</li>
	</ul>

	<div class="mt-3 max-w-[26rem] md:hidden">
		<TrainArrivalChart layout={TRAIN_COMPACT} {example} />
	</div>
	<div class="mt-3 hidden md:block">
		<TrainArrivalChart layout={TRAIN_WIDE} {example} />
	</div>

	<table aria-live="polite" class="mt-3.5 w-full border-collapse text-sm">
		<caption class="sr-only">The arrivals these reports give</caption>
		<thead>
			<tr class="border-y border-line-subtle">
				{#each ['Station', 'Arrival', 'Method'] as heading (heading)}
					<th
						scope="col"
						class="py-2 text-left text-[0.6875rem] font-semibold tracking-wider text-ink-muted uppercase"
					>
						{heading}
					</th>
				{/each}
			</tr>
		</thead>
		<tbody>
			{#each example.arrivals as arrival (arrival.before)}
				<tr class="border-b border-line-subtle">
					<td class="py-2.5 font-serif text-xl font-semibold text-ink-primary">
						{arrival.station}
					</td>
					{#if arrival.time === null}
						<td class="py-2.5 font-mono text-[0.9375rem] text-ink-muted">null</td>
						<td class="py-2.5 font-mono text-[0.9375rem] text-ink-muted">null</td>
					{:else}
						<td class="py-2.5 font-serif text-xl font-semibold text-ink-primary">
							{clock(arrival.time)}
						</td>
						<td class="py-2.5 font-mono text-[0.9375rem] text-ink-primary">poll_change</td>
					{/if}
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="mt-3.5 text-xs text-ink-muted">
		Made-up reports, drawn to show the rule. Not measured data.
	</p>
</figure>
