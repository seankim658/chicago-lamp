<script lang="ts">
	/**
	 * A year of one mode's service dates, one square each, shaded by the date's
	 * lowest feed coverage. CoverageLegend explains the shades.
	 */
	import { COVERAGE_MEANINGS, type CalendarWeek, type CoverageLevel } from '../archive.ts';
	import { dateSpan, dayLabel, shortMonth } from '../format.ts';
	import CoverageShade from './CoverageShade.svelte';

	let {
		weeks,
		label
	}: {
		weeks: readonly CalendarWeek[];
		/** The mode as the page names it, such as Bus. */
		label: string;
	} = $props();

	const WEEKDAYS = ['Mon', '', 'Wed', '', 'Fri', '', 'Sun'];

	const published = $derived(
		weeks.flatMap((week) => week.days).filter((day) => day.level !== 'outside')
	);
	const summary = $derived(
		published.length === 0
			? 'No published dates.'
			: `${label} coverage of each service date from ${dateSpan(published[0]!.date, published.at(-1)!.date)}.`
	);

	// A narrow screen scrolls the year, so it opens at the newest weeks, where the dates are.
	let scroller = $state<HTMLDivElement>();
	$effect(() => {
		if (scroller && weeks.length > 0) scroller.scrollLeft = scroller.scrollWidth;
	});

	function title(date: string, level: CoverageLevel): string | undefined {
		return level === 'outside'
			? undefined
			: `${label}, ${dayLabel(date)}, ${COVERAGE_MEANINGS[level]}`;
	}
</script>

<div class="relative overflow-x-auto" bind:this={scroller}>
	<div class="calendar" role="img" aria-label={summary}>
		<div class="weekdays" aria-hidden="true">
			<span></span>
			{#each WEEKDAYS as weekday, index (index)}
				<span>{weekday}</span>
			{/each}
		</div>
		<div class="weeks">
			{#each weeks as week (week.days[0]?.date)}
				<div class="week">
					<span class="month">{week.month === null ? '' : shortMonth(week.month)}</span>
					{#each week.days as day (day.date)}
						<CoverageShade level={day.level} title={title(day.date, day.level)} />
					{/each}
				</div>
			{/each}
		</div>
	</div>
</div>

<style>
	.calendar {
		--cell: 1.0625rem;
		display: flex;
		gap: 0.625rem;
		min-width: 68rem;
		font-size: 0.6875rem;
		color: var(--color-ink-muted);
	}

	.weekdays,
	.week {
		display: grid;
		grid-template-rows: 1.125rem repeat(7, var(--cell));
		row-gap: 3px;
		align-items: center;
	}

	.weeks {
		display: flex;
		flex: 1;
		justify-content: space-between;
		gap: 3px;
	}

	.week {
		width: var(--cell);
	}

	.month {
		white-space: nowrap;
		align-self: start;
	}
</style>
