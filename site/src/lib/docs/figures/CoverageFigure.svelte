<script lang="ts">
	/**
	 * Trips seen against the schedule: one made-up route and direction over one
	 * service date, in blocks of 3 hours, with one tab each for a full day, a
	 * day collection fails, and a day a journey splits. A trip CTA cancelled is
	 * drawn on every day. The chart is drawn
	 * twice, once for phones and once for wider screens, and the page shows one
	 * of them.
	 */
	import { COVERAGE_EXAMPLES, coverageReadout } from './coverage-examples.ts';
	import { COVERAGE_COMPACT, COVERAGE_WIDE } from './coverage-chart-layout.ts';
	import CoverageChart from './CoverageChart.svelte';

	let selectedId = $state(COVERAGE_EXAMPLES[0].id);

	const example = $derived(
		COVERAGE_EXAMPLES.find((item) => item.id === selectedId) ?? COVERAGE_EXAMPLES[0]
	);
	const cells = $derived(coverageReadout(example));
</script>

<figure
	class="not-prose my-10 border-t border-b border-t-ink-primary border-b-line-subtle pt-5 pb-4 sm:pt-6"
>
	<figcaption>
		<span
			class="block font-serif text-xl leading-snug font-semibold text-ink-primary sm:text-[1.375rem]"
		>
			Trips seen against the schedule
		</span>
		<span class="mt-1.5 block text-sm leading-normal text-ink-secondary">
			One route and direction over one service date. Each square is a trip the schedule starts in
			that block of 3 hours.
		</span>
	</figcaption>

	<div
		role="group"
		aria-label="Example"
		class="mt-4 grid grid-cols-3 gap-0.5 rounded-full bg-surface-sunken p-0.75 sm:inline-flex"
	>
		{#each COVERAGE_EXAMPLES as item (item.id)}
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
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<rect x="0.75" y="0.75" width="10.5" height="10.5" rx="2" class="fill-accent" />
			</svg>
			A trip, seen
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<rect
					x="0.75"
					y="0.75"
					width="10.5"
					height="10.5"
					rx="2"
					fill="none"
					stroke-width="1.5"
					class="stroke-ink-primary"
				/>
			</svg>
			A trip, not seen
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<rect
					x="0.75"
					y="0.75"
					width="10.5"
					height="10.5"
					rx="2"
					fill="none"
					stroke-width="1.5"
					class="stroke-ink-muted"
				/>
				<line x1="2.5" y1="9.5" x2="9.5" y2="2.5" stroke-width="1.5" class="stroke-ink-muted" />
			</svg>
			A trip CTA cancelled
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<rect
					x="0.75"
					y="0.75"
					width="10.5"
					height="10.5"
					rx="2"
					stroke-width="1.5"
					stroke-dasharray="2 2"
					fill-opacity="0.6"
					class="fill-line-strong stroke-ink-muted"
				/>
			</svg>
			A second journey on a trip
		</li>
		<li class="flex items-center gap-1.5">
			<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12">
				<circle
					cx="6"
					cy="6"
					r="4.5"
					stroke-width="1.5"
					class="fill-surface-page stroke-ink-primary"
				/>
			</svg>
			A fragment
		</li>
	</ul>

	<div class="mt-4 max-w-[26rem] md:hidden">
		<CoverageChart layout={COVERAGE_COMPACT} {example} />
	</div>
	<div class="mt-4 hidden md:block">
		<CoverageChart layout={COVERAGE_WIDE} {example} />
	</div>

	<dl
		aria-live="polite"
		class="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-line-subtle pt-3.5 sm:grid-cols-4"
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
		Made-up trips, drawn to show the rule. Not measured data.
	</p>
</figure>
