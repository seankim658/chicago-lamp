<script lang="ts">
	/**
	 * A year of service dates, one square each, shaded by the date's lowest feed
	 * coverage. The shades darken with each step down, so they read in grey too.
	 */
	import {
		COVERAGE_LOW_PERCENT,
		COVERAGE_WARNING_PERCENT,
		type CalendarWeek,
		type CoverageLevel
	} from '../archive.ts';
	import { dateSpan, dayLabel, shortMonth } from '../format.ts';

	let { weeks }: { weeks: readonly CalendarWeek[] } = $props();

	const WEEKDAYS = ['Mon', '', 'Wed', '', 'Fri', '', 'Sun'];

	const MEANINGS: Record<CoverageLevel, string> = {
		full: '100%',
		high: `${COVERAGE_WARNING_PERCENT} to 99.99%`,
		warning: `${COVERAGE_LOW_PERCENT} to ${COVERAGE_WARNING_PERCENT}%`,
		low: `under ${COVERAGE_LOW_PERCENT}%`,
		unknown: 'coverage unknown',
		missing: 'a file missing',
		outside: 'outside the archive'
	};
	const LEGEND = Object.entries(MEANINGS) as [CoverageLevel, string][];

	const published = $derived(
		weeks.flatMap((week) => week.days).filter((day) => day.level !== 'outside')
	);
	const summary = $derived(
		published.length === 0
			? 'No published dates.'
			: `Coverage of each service date from ${dateSpan(published[0]!.date, published.at(-1)!.date)}.`
	);

	// A narrow screen scrolls the year, so it opens at the newest weeks, where the dates are.
	let scroller = $state<HTMLDivElement>();
	$effect(() => {
		if (scroller && weeks.length > 0) scroller.scrollLeft = scroller.scrollWidth;
	});

	function title(date: string, level: CoverageLevel): string | undefined {
		return level === 'outside' ? undefined : `${dayLabel(date)}, ${MEANINGS[level]}`;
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
						<span class="day {day.level}" title={title(day.date, day.level)}></span>
					{/each}
				</div>
			{/each}
		</div>
	</div>
</div>

<ul class="mt-5 flex flex-wrap gap-x-5 gap-y-2 text-xs text-ink-secondary" aria-label="Legend">
	{#each LEGEND as [level, meaning] (level)}
		<li class="flex items-center gap-1.5">
			<span class="day {level} legend" aria-hidden="true"></span>{meaning}
		</li>
	{/each}
</ul>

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

	.day {
		display: block;
		width: var(--cell);
		height: var(--cell);
		border-radius: 3px;
		box-sizing: border-box;
	}

	.day.legend {
		width: 0.75rem;
		height: 0.75rem;
	}

	.full {
		background: #e3ddd1;
	}
	.high {
		background: #ebc48d;
	}
	.warning {
		background: #c9862e;
	}
	.low {
		background: #7a3410;
	}
	.unknown {
		background: var(--color-surface-sunken);
		border: 1px dotted var(--color-ink-muted);
	}
	.missing {
		border: 1px dashed var(--color-line-strong);
	}
	/* Quieter than every published shade, so the archive's dates still stand out. */
	.outside {
		background: var(--color-surface-sunken);
	}

	/* On a dark page the shades brighten as coverage falls, so trouble still stands out. */
	:global(:root[data-theme='dark']) .full {
		background: #3a342c;
	}
	:global(:root[data-theme='dark']) .high {
		background: #6e5534;
	}
	:global(:root[data-theme='dark']) .warning {
		background: #b8812f;
	}
	:global(:root[data-theme='dark']) .low {
		background: #ecb46e;
	}
</style>
