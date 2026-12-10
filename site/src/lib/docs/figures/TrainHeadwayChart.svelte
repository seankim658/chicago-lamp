<script lang="ts">
	import { minutesText, timeOfDay } from './headway-examples.ts';
	import { spanX } from './spans.ts';
	import TimeAxis from './TimeAxis.svelte';
	import { MAX_GAP_SECONDS, type Report } from './train-arrivals.ts';
	import { describeTrains, PLATFORM, type TrainHeadwayExample } from './train-headway-examples.ts';
	import { rowY, type TrainHeadwayChartLayout } from './train-headway-chart-layout.ts';

	let { layout, example }: { layout: TrainHeadwayChartLayout; example: TrainHeadwayExample } =
		$props();

	const platformY = $derived(rowY(layout, PLATFORM));
	const bracketY = $derived(layout.bottom + layout.bracketDrop);
	const noteY = $derived(Math.min(...Object.values(layout.rows)) - 22);
	const morning = $derived(example.spans[0][0] < 12 * 3600);

	function x(seconds: number): number {
		return spanX(layout, example.spans, seconds);
	}

	/** Each pair of reports in a run, and how to draw the line between them. */
	function steps(reports: readonly Report[]) {
		return reports.slice(1).map((report, index) => {
			const before = reports[index];
			return {
				before,
				report,
				change: report.station !== before.station,
				gap: report.seconds - before.seconds > MAX_GAP_SECONDS
			};
		});
	}
</script>

<svg
	role="img"
	aria-label={describeTrains(example)}
	viewBox="0 0 {layout.width} {layout.height}"
	class="block h-auto w-full font-sans"
>
	<text x={layout.left} y="14" class="fill-ink-muted text-[11px]">
		Next station Train Tracker names
	</text>
	{#each Object.entries(layout.rows) as [station, y] (station)}
		<line
			x1={layout.left}
			x2={layout.right}
			y1={y}
			y2={y}
			stroke-dasharray={station === PLATFORM ? '3 4' : undefined}
			class={station === PLATFORM ? 'stroke-ink-muted' : 'stroke-line-subtle'}
		/>
		<text x={layout.left - 10} y={y + 4} text-anchor="end" class="fill-ink-muted text-[11px]">
			{layout.stationLabel(station)}
		</text>
	{/each}
	<TimeAxis
		{layout}
		spans={example.spans}
		label={timeOfDay}
		title="Time of day, {morning ? 'a.m.' : 'p.m.'}"
	/>

	{#each example.rows as row, index (index)}
		{#if row.arrival === null}
			{@const [from, to] = row.window}
			<rect
				x={x(from)}
				y={platformY - 8}
				width={x(to) - x(from)}
				height="16"
				fill-opacity="0.18"
				stroke-dasharray="2 2"
				class="fill-accent stroke-accent"
			/>
			<line
				x1={x(from)}
				x2={x(from)}
				y1={noteY + 4}
				y2={platformY - 8}
				stroke-dasharray="1 2"
				class="stroke-accent"
			/>
			<text x={x(from) - 4} y={noteY} font-size={layout.noteSize} class="fill-accent font-semibold">
				{layout.untimedNote(row.run)}
			</text>
		{/if}
	{/each}

	{#each example.runs as run (run.run)}
		{#each steps(run.reports) as step (step.report.seconds)}
			<line
				x1={x(step.before.seconds)}
				x2={x(step.report.seconds)}
				y1={rowY(layout, step.before.station)}
				y2={rowY(layout, step.report.station)}
				stroke-width={step.change ? 1.5 : 1.75}
				stroke-dasharray={step.change ? '2 4' : undefined}
				class="stroke-ink-primary"
			/>
			{#if step.gap}
				{#each [step.before, step.report] as end (end.seconds)}
					<circle
						cx={x(end.seconds)}
						cy={rowY(layout, end.station)}
						r="3.5"
						class="fill-ink-primary"
					/>
				{/each}
			{/if}
		{/each}
		{@const last = run.reports[run.reports.length - 1]}
		<text
			x={x(last.seconds) + 5}
			y={rowY(layout, last.station) + 4}
			class="fill-ink-primary text-[11px] font-semibold"
		>
			{run.run}
		</text>
	{/each}

	{#each example.rows as row, index (index)}
		{#if row.arrival !== null}
			<line
				x1={x(row.arrival)}
				x2={x(row.arrival)}
				y1={platformY}
				y2={bracketY}
				stroke-dasharray="1 3"
				class="stroke-line-strong"
			/>
			{#if row.previous !== null}
				{@const from = x(row.previous) + 3}
				{@const to = x(row.arrival) - 3}
				{@const kept = row.headway !== null}
				<g stroke-width="1.5" class={kept ? 'stroke-accent' : 'stroke-ink-muted'}>
					<line
						x1={from}
						x2={to}
						y1={bracketY}
						y2={bracketY}
						stroke-dasharray={kept ? undefined : '3 3'}
					/>
					<line x1={from} x2={from} y1={bracketY - 4} y2={bracketY + 4} />
					<line x1={to} x2={to} y1={bracketY - 4} y2={bracketY + 4} />
				</g>
				<text
					x={(from + to) / 2}
					y={bracketY + 16}
					text-anchor="middle"
					font-size={layout.noteSize}
					class={kept ? 'fill-accent font-semibold' : 'fill-ink-muted'}
				>
					{row.headway === null ? 'null' : minutesText(row.headway)}
				</text>
			{/if}
		{/if}
	{/each}

	{#each example.rows as row, index (index)}
		{#if row.arrival !== null}
			<circle
				cx={x(row.arrival)}
				cy={platformY}
				r={layout.dotRadius}
				stroke-width="2"
				class="fill-accent stroke-surface-page"
			/>
		{/if}
	{/each}
</svg>
