<script lang="ts">
	/** Older service dates by month, newest first. Each opens to its dates. */
	import type { MonthSummary } from '../archive.ts';
	import { dayRange, formatBytes, monthLabel } from '../format.ts';
	import CoverageFigure from './CoverageFigure.svelte';
	import DateTable from './DateTable.svelte';

	let { months, newest }: { months: readonly MonthSummary[]; newest: string } = $props();

	const COLUMNS = ['Dates', 'Bus Tracker', 'GTFS-RT bus', 'Train Tracker', 'GTFS-RT rail', 'Size'];
</script>

<div class="relative overflow-x-auto rounded-[10px] border border-line-default bg-surface-raised">
	<div class="min-w-[60rem]">
		<div class="row heading" aria-hidden="true">
			<span></span><span>Month</span>
			{#each COLUMNS as column (column)}<span>{column}</span>{/each}
		</div>
		{#each months as month (month.month)}
			<details class="border-b border-line-subtle last-of-type:border-b-0">
				<summary class="row cursor-pointer text-sm">
					<svg class="chevron" viewBox="0 0 16 16" aria-hidden="true">
						<path d="M6 4l4 4-4 4" />
					</svg>
					<span class="font-semibold">{monthLabel(month.month)}</span>
					<span>{dayRange(month.firstDay, month.lastDay)}</span>
					<CoverageFigure percent={month.lowest.busVehicles} />
					<CoverageFigure percent={month.lowest.busGtfsrt} />
					<CoverageFigure percent={month.lowest.trainPositions} />
					<CoverageFigure percent={month.lowest.railGtfsrt} />
					<span class="tabular-nums">{formatBytes(month.sizeBytes)}</span>
				</summary>
				<div class="pb-4 pl-15">
					<DateTable dates={month.dates} {newest} detailed={false} />
				</div>
			</details>
		{/each}
		<p class="bg-surface-page px-5 py-3 text-xs text-ink-muted">
			Each figure is the month's lowest day for that feed.
		</p>
	</div>
</div>

<style>
	.row {
		display: grid;
		grid-template-columns: 1.75rem 1.6fr 1fr 1fr 1fr 1fr 1fr 1fr;
		gap: 0.75rem;
		align-items: center;
		padding: 0.875rem 1.25rem;
	}

	.heading {
		padding-block: 0.75rem;
		background: var(--color-surface-sunken);
		border-bottom: 1px solid var(--color-line-default);
		font-size: 0.6875rem;
		font-weight: 500;
		letter-spacing: 0.04em;
		text-transform: uppercase;
		color: var(--color-ink-secondary);
	}

	summary {
		list-style: none;
	}

	summary::-webkit-details-marker {
		display: none;
	}

	.chevron {
		width: 1rem;
		height: 1rem;
		fill: none;
		stroke: var(--color-ink-secondary);
		stroke-width: 1.6;
		transition: transform 0.15s ease;
	}

	details[open] .chevron {
		transform: rotate(90deg);
	}

	@media (prefers-reduced-motion: reduce) {
		.chevron {
			transition: none;
		}
	}
</style>
