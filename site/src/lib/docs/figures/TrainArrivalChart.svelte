<script lang="ts">
	import { clock } from './stop-timing.ts';
	import { describeRun, type TrainExample } from './train-arrival-examples.ts';
	import { trainX, trainY, type TrainChartLayout } from './train-chart-layout.ts';

	let { layout, example }: { layout: TrainChartLayout; example: TrainExample } = $props();

	const reports = $derived(example.reports);
	const arrivals = $derived(example.arrivals);
	const timed = $derived(arrivals.filter((arrival) => arrival.time !== null));
	const labelled = $derived(timed[0]);
	const untimed = $derived(
		arrivals.find((arrival) => arrival.time === null && !arrival.flickered && !arrival.beforeSplit)
	);
	const split = $derived(arrivals.find((arrival) => arrival.beforeSplit));
	const flicker = $derived(arrivals.find((arrival) => arrival.flickered));
	const highlighted = $derived(
		new Set(timed.flatMap((arrival) => [arrival.before, arrival.after]))
	);
	const topRow = $derived(Math.min(...Object.values(layout.rows)));

	function x(seconds: number): number {
		return trainX(layout, seconds);
	}

	function y(station: string): number {
		return trainY(layout, station);
	}

	/** Whether a note starting just right of x would run past the chart's right edge. */
	function fitsRightOf(xStart: number, text: string): boolean {
		return xStart + text.length * layout.noteSize * 0.56 <= layout.width;
	}
</script>

<svg
	role="img"
	aria-label={describeRun(example)}
	viewBox="0 0 {layout.width} {layout.height}"
	class="block h-auto w-full font-sans"
>
	<text x={layout.left} y="14" class="fill-ink-muted text-[11px]">
		Next station Train Tracker names
	</text>
	{#each Object.entries(layout.rows) as [station, rowY] (station)}
		<line x1={layout.left} x2={layout.right} y1={rowY} y2={rowY} class="stroke-line-subtle" />
		<text x={layout.left - 10} y={rowY + 4} text-anchor="end" class="fill-ink-muted text-[11px]">
			{layout.stationLabel(station)}
		</text>
	{/each}
	<line
		x1={layout.left}
		x2={layout.right}
		y1={layout.bottom}
		y2={layout.bottom}
		class="stroke-ink-primary"
	/>
	{#each layout.secondTicks as seconds (seconds)}
		<text
			x={x(seconds)}
			y={layout.bottom + 16}
			text-anchor="middle"
			class="fill-ink-muted text-[11px]"
		>
			{clock(seconds)}
		</text>
	{/each}
	<text x={layout.right} y={layout.height - 4} text-anchor="end" class="fill-ink-muted text-[11px]">
		Minutes after the first report
	</text>

	{#each timed as arrival (arrival.before)}
		{@const from = x(reports[arrival.before].seconds)}
		<rect
			x={from}
			y={topRow - 18}
			width={x(reports[arrival.after].seconds) - from}
			height={layout.bottom - topRow + 18}
			class="fill-accent opacity-10"
		/>
	{/each}

	{#each reports.slice(1) as report, index (index)}
		{@const previous = reports[index]}
		<line
			x1={x(previous.seconds)}
			y1={y(previous.station)}
			x2={x(report.seconds)}
			y2={y(report.station)}
			stroke-width="1.5"
			stroke-dasharray={previous.station === report.station ? undefined : '2 4'}
			class="stroke-line-strong"
		/>
	{/each}

	{#each timed as arrival (arrival.before)}
		{#if arrival.time !== null}
			<line
				x1={x(arrival.time)}
				x2={x(arrival.time)}
				y1={y(arrival.station)}
				y2={layout.bottom}
				stroke-width="1.5"
				stroke-dasharray="4 3"
				class="stroke-accent"
			/>
		{/if}
	{/each}

	{#if labelled !== undefined && labelled.time !== null}
		{@const at = x(labelled.time)}
		{@const first = `Arrival at ${labelled.station}: ${clock(labelled.time)}`}
		{@const second = 'Halfway between the reports'}
		{@const right = fitsRightOf(at + 9, second)}
		{@const noteY = y(labelled.station) + 24}
		<text
			x={right ? at + 9 : at - 9}
			y={noteY}
			text-anchor={right ? 'start' : 'end'}
			font-size={layout.noteSize}
			class="fill-accent font-semibold"
		>
			{first}
		</text>
		<text
			x={right ? at + 9 : at - 9}
			y={noteY + layout.noteSize + 3}
			text-anchor={right ? 'start' : 'end'}
			font-size={layout.noteSize}
			class="fill-ink-secondary"
		>
			{second}
		</text>
	{/if}

	{#if untimed !== undefined}
		{@const from = x(reports[untimed.before].seconds)}
		{@const to = x(reports[untimed.after].seconds)}
		{@const bracketY = layout.bottom - 16}
		{@const gap = clock(reports[untimed.after].seconds - reports[untimed.before].seconds)}
		<line x1={from} x2={to} y1={bracketY} y2={bracketY} class="stroke-ink-primary" />
		<line x1={from} x2={from} y1={bracketY - 5} y2={bracketY + 5} class="stroke-ink-primary" />
		<line x1={to} x2={to} y1={bracketY - 5} y2={bracketY + 5} class="stroke-ink-primary" />
		<text
			x={(from + to) / 2}
			y={bracketY - 8}
			text-anchor="middle"
			font-size={layout.noteSize}
			class="fill-ink-primary"
		>
			{layout.gapLabel(gap)}
		</text>
		<text
			x={from - 10}
			y={y(untimed.station) - 12}
			text-anchor="end"
			font-size={layout.noteSize}
			class="fill-ink-primary font-semibold"
		>
			No time at {untimed.station}
		</text>
	{/if}

	{#if split !== undefined}
		{@const before = reports[split.before]}
		{@const cutX = (x(before.seconds) + x(reports[split.after].seconds)) / 2}
		{@const [bold, plain] = layout.splitNote(reports[split.after].station)}
		{@const noteY = layout.splitNoteAtTop ? topRow - 34 : layout.bottom - 14 - layout.noteSize}
		<line
			x1={cutX}
			x2={cutX}
			y1={topRow - 18}
			y2={layout.bottom}
			stroke-width="1.5"
			stroke-dasharray="4 3"
			class="stroke-ink-primary"
		/>
		<text
			x={cutX - 6}
			y={noteY}
			text-anchor="end"
			font-size={layout.noteSize}
			class="fill-ink-primary font-semibold"
		>
			{bold}
		</text>
		<text
			x={cutX - 6}
			y={noteY + layout.noteSize + 3}
			text-anchor="end"
			font-size={layout.noteSize}
			class="fill-ink-secondary"
		>
			{plain}
		</text>
		<text
			x={x(before.seconds) - 10}
			y={y(split.station) - 12}
			text-anchor="end"
			font-size={layout.noteSize}
			class="fill-ink-primary font-semibold"
		>
			No time at {split.station}
		</text>
	{/if}

	{#if flicker !== undefined}
		{@const at = x(reports[flicker.before].seconds)}
		{@const rowY = y(flicker.station)}
		<text
			x={at + 9}
			y={rowY - 17 - layout.noteSize}
			font-size={layout.noteSize}
			class="fill-ink-primary font-semibold"
		>
			Flicker
		</text>
		<text x={at + 9} y={rowY - 14} font-size={layout.noteSize} class="fill-ink-secondary">
			{flicker.station} keeps a row, no time
		</text>
	{/if}

	{#each reports as report, index (index)}
		{#if flicker !== undefined && flicker.before === index}
			<circle
				cx={x(report.seconds)}
				cy={y(report.station)}
				r={layout.reportRadius}
				stroke-width="1.5"
				class="fill-surface-page stroke-ink-primary"
			/>
		{:else if highlighted.has(index)}
			<circle
				cx={x(report.seconds)}
				cy={y(report.station)}
				r={layout.reportRadius + 1}
				stroke-width="2"
				class="fill-accent stroke-surface-page"
			/>
		{:else}
			<circle
				cx={x(report.seconds)}
				cy={y(report.station)}
				r={layout.reportRadius}
				class="fill-ink-primary"
			/>
		{/if}
	{/each}

	{#each timed as arrival (arrival.before)}
		{#if arrival.time !== null}
			<circle
				cx={x(arrival.time)}
				cy={y(arrival.station)}
				r={layout.reportRadius + 1.5}
				stroke-width="2"
				class="fill-surface-page stroke-accent"
			/>
		{/if}
	{/each}
</svg>
