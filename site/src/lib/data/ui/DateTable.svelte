<script lang="ts">
	/** Service dates, one row each, with each file's link and each feed's coverage. */
	import { feedPercent, isRebuilt } from '../archive.ts';
	import { dayLabel } from '../format.ts';
	import type { ServiceDate } from '../manifest.ts';
	import CoverageFigure from './CoverageFigure.svelte';
	import FileLink from './FileLink.svelte';

	let {
		dates,
		newest,
		detailed = true
	}: {
		/** Newest first. */
		dates: readonly ServiceDate[];
		/** The newest published date, which decides the dates still rebuilt each night. */
		newest: string;
		/** Whether to show each file's size and row count. */
		detailed?: boolean;
	} = $props();
</script>

<div class="relative overflow-x-auto">
	<table class="dates min-w-[66rem] text-sm">
		<thead>
			<tr>
				<th scope="col" class="w-[12%]">Service date</th>
				<th scope="col" class="mode w-[13%]">Bus events</th>
				<th scope="col" class="w-[10%]">Bus Tracker</th>
				<th scope="col" class="w-[10%]">GTFS-RT</th>
				<th scope="col" class="w-[10%]">Bus trips</th>
				<th scope="col" class="mode w-[13%]">Rail events</th>
				<th scope="col" class="w-[12%]">Train Tracker</th>
				<th scope="col" class="w-[10%]">GTFS-RT</th>
				<th scope="col" class="w-[10%]">Rail trips</th>
			</tr>
		</thead>
		<tbody>
			{#each dates as date (date.date)}
				{@const day = dayLabel(date.date)}
				<tr>
					<th scope="row" class="font-medium whitespace-nowrap">
						{day}
						{#if isRebuilt(date.date, newest)}
							<div class="mt-0.5 text-xs font-normal text-ink-muted">Rebuilt nightly</div>
						{/if}
					</th>
					<td class="mode">
						<FileLink file={date.busEvents} label="Bus events for {day}" {detailed} />
					</td>
					<td><CoverageFigure percent={feedPercent(date.busEvents, 'bus_vehicles')} /></td>
					<td>
						<CoverageFigure percent={feedPercent(date.busEvents, 'gtfsrt_vehicle_positions')} />
					</td>
					<td>
						<FileLink file={date.busTrips} label="Bus trips for {day}" detailed={false} />
					</td>
					<td class="mode">
						<FileLink file={date.railEvents} label="Rail events for {day}" {detailed} />
					</td>
					<td><CoverageFigure percent={feedPercent(date.railEvents, 'train_positions')} /></td>
					<td>
						<CoverageFigure percent={feedPercent(date.railEvents, 'gtfsrt_vehicle_positions')} />
					</td>
					<td>
						<FileLink file={date.railTrips} label="Rail trips for {day}" detailed={false} />
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.dates {
		width: 100%;
		border-collapse: separate;
		border-spacing: 0;
	}

	.dates :is(th, td) {
		padding: 0.75rem 0.875rem;
		border-bottom: 1px solid var(--color-line-subtle);
		text-align: left;
		vertical-align: top;
	}

	.dates thead th {
		background: var(--color-surface-sunken);
		border-bottom-color: var(--color-line-default);
		font-size: 0.75rem;
		font-weight: 500;
		letter-spacing: 0.04em;
		text-transform: uppercase;
		color: var(--color-ink-secondary);
	}

	.dates tbody tr:last-child :is(th, td) {
		border-bottom: 0;
	}

	.dates .mode {
		border-left: 1px solid var(--color-line-default);
	}
</style>
