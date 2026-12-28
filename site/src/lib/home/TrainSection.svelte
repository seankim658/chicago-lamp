<script lang="ts">
	/**
	 * The home page's chart of real trains, with what it shows and leaves out.
	 *
	 * Its space is held while the trains load. Without them the section goes.
	 */
	import { onMount } from 'svelte';
	import { BuiltFile } from './built-file.svelte.ts';
	import TrainChart from './TrainChart.svelte';
	import { chartTitle, parseTrainChart } from './train-chart.ts';

	const trains = new BuiltFile('/trains.json', parseTrainChart);
	const chart = $derived(trains.content);

	onMount(() => trains.load());
</script>

{#if !trains.missing}
	<section
		aria-labelledby={chart ? 'chart-title' : undefined}
		class="min-h-[63rem] bg-surface-sunken py-9 sm:min-h-[54rem] sm:py-11"
	>
		{#if chart}
			<div class="mx-auto max-w-[82.5rem] px-6 sm:px-12">
				<div class="flex flex-col gap-x-12 gap-y-2 lg:flex-row lg:justify-between">
					<h2
						id="chart-title"
						class="flex items-baseline gap-3 font-sans text-lg leading-snug font-semibold sm:text-xl"
					>
						<span
							aria-hidden="true"
							class="size-3.5 flex-none shadow-[inset_0_0_0_1px_var(--color-swatch-ring)]"
							style:background-color={chart.line.color}
						></span>
						<span class="text-balance">{chartTitle(chart)}</span>
					</h2>
					<p class="max-w-[38rem]">
						Each line is one train. It moves down the chart from station to station as time passes
						from left to right.
					</p>
				</div>
				<TrainChart {chart} />
				<p class="mt-2 max-w-[60rem] text-sm text-ink-secondary">
					The chart runs from {chart.stations[0].name} to {chart.stations.at(-1)?.name}, since the
					data has no arrival times for these trains at the ends of the line. Where a train has no
					time at a station, its line runs straight to the next one.
				</p>
			</div>
		{/if}
	</section>
{/if}
