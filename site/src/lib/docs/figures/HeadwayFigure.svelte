<script lang="ts">
	/**
	 * How long since the bus before: a chart of made-up buses passing one
	 * stop, with one tab each for buses all seen, a bus that passed unseen, and
	 * a bus of another service date. The chart is drawn twice, once for phones
	 * and once for wider screens, and the page shows one of them.
	 */
	import { HEADWAY_EXAMPLES, minutesText, reasonText, timeOfDay } from './headway-examples.ts';
	import { HEADWAY_COMPACT, HEADWAY_WIDE } from './headway-chart-layout.ts';
	import HeadwayChart from './HeadwayChart.svelte';

	let selectedId = $state(HEADWAY_EXAMPLES[0].id);

	const example = $derived(
		HEADWAY_EXAMPLES.find((item) => item.id === selectedId) ?? HEADWAY_EXAMPLES[0]
	);
</script>

<figure
	class="not-prose my-10 border-t border-b border-t-ink-primary border-b-line-subtle pt-5 pb-4 sm:pt-6"
>
	<figcaption>
		<span
			class="block font-serif text-xl leading-snug font-semibold text-ink-primary sm:text-[1.375rem]"
		>
			How long since the bus before
		</span>
		<span class="mt-1.5 block text-sm leading-normal text-ink-secondary">
			Each line is one bus on the same route and direction. The dashed line across them is one stop.
		</span>
	</figcaption>

	<div
		role="group"
		aria-label="Example"
		class="mt-4 grid grid-cols-3 gap-0.5 rounded-full bg-surface-sunken p-0.75 sm:inline-flex"
	>
		{#each HEADWAY_EXAMPLES as item (item.id)}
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
			<svg aria-hidden="true" width="16" height="10" viewBox="0 0 16 10">
				<line x1="1" y1="9" x2="15" y2="1" stroke-width="1.75" class="stroke-ink-primary" />
			</svg>
			A bus
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<circle cx="6" cy="6" r="5.5" class="fill-accent" />
			</svg>
			It leaves the stop
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="18" height="10" viewBox="0 0 18 10">
				<rect
					x="0.5"
					y="0.5"
					width="17"
					height="9"
					fill-opacity="0.18"
					stroke-dasharray="2 2"
					class="fill-accent stroke-accent"
				/>
			</svg>
			It passed sometime here
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="16" height="10" viewBox="0 0 16 10">
				<line
					x1="1"
					y1="9"
					x2="15"
					y2="1"
					stroke-width="1.5"
					stroke-dasharray="4 3"
					class="stroke-line-strong"
				/>
			</svg>
			A bus of another service date
		</li>
	</ul>

	<div class="mt-3 max-w-[26rem] md:hidden">
		<HeadwayChart layout={HEADWAY_COMPACT} {example} />
	</div>
	<div class="mt-3 hidden md:block">
		<HeadwayChart layout={HEADWAY_WIDE} {example} />
	</div>

	<table aria-live="polite" class="mt-3.5 w-full border-collapse text-sm">
		<caption class="sr-only">The headways these buses get</caption>
		<thead>
			<tr class="border-y border-line-subtle">
				{#each ['Bus', 'Left the stop', 'Headway'] as heading, index (heading)}
					<th
						scope="col"
						class={[
							'py-2 text-left text-[0.6875rem] font-semibold tracking-wider text-ink-muted uppercase',
							index === 0 && 'w-11 sm:w-20',
							index === 1 && 'w-26 sm:w-40'
						]}
					>
						{heading}
					</th>
				{/each}
			</tr>
		</thead>
		<tbody>
			{#each example.rows as row (row.bus)}
				<tr class="border-b border-line-subtle align-top">
					<td class="py-2.5 font-serif text-xl leading-7 font-semibold text-ink-primary">
						{row.bus}
					</td>
					{#if row.departure === null}
						<td class="py-2.5 font-mono text-[0.9375rem] leading-7 text-ink-muted">null</td>
					{:else}
						<td class="py-2.5 font-serif text-xl leading-7 font-semibold text-ink-primary">
							{timeOfDay(row.departure)}
						</td>
					{/if}
					<td class="py-2.5">
						{#if row.headway === null}
							<span class="font-mono text-[0.9375rem] leading-7 text-ink-muted">null</span>
						{:else}
							<span class="font-serif text-xl leading-7 font-semibold text-ink-primary">
								{minutesText(row.headway)}
							</span>
						{/if}
						{#if row.reason !== null}
							<span class="mt-0.5 block text-[0.8125rem] leading-snug text-ink-secondary">
								{reasonText(example, row.reason)}
							</span>
						{/if}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="mt-3.5 text-xs text-ink-muted">
		Made-up buses, drawn to show the rule. Not measured data.
	</p>
</figure>
