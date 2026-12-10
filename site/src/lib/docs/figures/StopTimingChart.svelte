<script lang="ts">
	import { clock, NEAR_FEET } from './stop-timing.ts';
	import { describe, STOP_FEET, type Example } from './stop-timing-examples.ts';
	import { feetLabel, xOf, yOf, type ChartLayout } from './chart-layout.ts';

	let { layout, example }: { layout: ChartLayout; example: Example } = $props();

	const pings = $derived(example.pings);
	const result = $derived(example.result);
	const points = $derived(pings.map((ping) => ({ x: x(ping.seconds), y: y(ping.feet) })));
	const used = $derived(new Set(result.method === null ? [] : result.used));
	const stopY = $derived(y(STOP_FEET));
	const bandTop = $derived(y(STOP_FEET + NEAR_FEET));
	const bandBottom = $derived(y(STOP_FEET - NEAR_FEET));
	const below = $derived(layout.bottom - stopY);

	function x(seconds: number): number {
		return xOf(layout, seconds);
	}

	function y(feet: number): number {
		return yOf(layout, feet);
	}

	function line(from: number, to: number): string {
		return points
			.slice(from, to + 1)
			.map((point) => `${point.x},${point.y}`)
			.join(' ');
	}

	/** Where the straight line between two pings crosses the stop. */
	function crossing(from: number, to: number): number {
		const a = points[from];
		const b = points[to];
		return a.x + ((stopY - a.y) / (b.y - a.y)) * (b.x - a.x);
	}
</script>

<svg
	role="img"
	aria-label={describe(example)}
	viewBox="0 0 {layout.width} {layout.height}"
	class="block h-auto w-full font-sans"
>
	<text x={layout.left} y="12" class="fill-ink-muted text-[11px]">{layout.feetTitle}</text>
	{#each layout.feetTicks as feet (feet)}
		{#if feet > 0}
			<line
				x1={layout.left}
				x2={layout.right}
				y1={y(feet)}
				y2={y(feet)}
				class="stroke-line-subtle"
			/>
		{/if}
		<text x={layout.left - 8} y={y(feet) + 4} text-anchor="end" class="fill-ink-muted text-[11px]">
			{feetLabel(layout, feet)}
		</text>
	{/each}
	<rect
		x={layout.left}
		y={bandTop}
		width={layout.right - layout.left}
		height={bandBottom - bandTop}
		class="fill-line-subtle"
	/>
	<line
		x1={layout.left}
		x2={layout.right}
		y1={stopY}
		y2={stopY}
		stroke-dasharray="3 4"
		class="stroke-ink-muted"
	/>
	<text
		x={layout.left + 8}
		y={stopY - 6}
		class="fill-ink-muted text-[10px] font-semibold tracking-[0.06em]"
	>
		STOP
	</text>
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
		Minutes after the first ping
	</text>

	{#if result.method === 'observed'}
		{@const xa = x(result.arrival)}
		{@const xd = x(result.departure)}
		{@const lineTop = layout.labelsOutside ? layout.top - 4 : layout.top}
		{@const labelY = layout.labelsOutside ? layout.top - 8 : layout.top + 10}
		<rect
			x={xa}
			y={bandTop}
			width={xd - xa}
			height={bandBottom - bandTop}
			class="fill-accent opacity-15"
		/>
		<line
			x1={xa}
			x2={xa}
			y1={lineTop}
			y2={layout.bottom}
			stroke-width="1.5"
			class="stroke-accent"
		/>
		<line
			x1={xd}
			x2={xd}
			y1={lineTop}
			y2={layout.bottom}
			stroke-width="1.5"
			class="stroke-accent"
		/>
		<text
			x={layout.labelsOutside ? xa - 6 : xa + 6}
			y={labelY}
			text-anchor={layout.labelsOutside ? 'end' : 'start'}
			font-size={layout.noteSize}
			class="fill-accent font-semibold"
		>
			Arrival
		</text>
		<text
			x={layout.labelsOutside ? xd + 6 : xd - 6}
			y={labelY}
			text-anchor={layout.labelsOutside ? 'start' : 'end'}
			font-size={layout.noteSize}
			class="fill-accent font-semibold"
		>
			Departure
		</text>
		<text
			x={(xa + xd) / 2}
			y={bandTop - 8}
			text-anchor="middle"
			font-size={layout.noteSize}
			class="fill-ink-secondary"
		>
			Dwell {clock(result.departure - result.arrival)}
		</text>
		<polyline
			points={line(0, points.length - 1)}
			fill="none"
			stroke-width="1.5"
			class="stroke-line-strong"
		/>
	{:else if result.method === 'interpolated'}
		{@const [from, to] = result.used}
		{@const cx = x(result.time)}
		{@const noteY = stopY + below * 0.45}
		<line
			x1={cx}
			x2={cx}
			y1={stopY}
			y2={layout.bottom}
			stroke-width="1.5"
			stroke-dasharray="4 3"
			class="stroke-accent"
		/>
		<polyline
			points={line(0, points.length - 1)}
			fill="none"
			stroke-width="1.5"
			class="stroke-line-strong"
		/>
		<polyline points={line(from, to)} fill="none" stroke-width="2" class="stroke-accent" />
		<text x={cx + 9} y={noteY} font-size={layout.noteSize} class="fill-accent font-semibold">
			Worked out: {clock(result.time)}
		</text>
		<text
			x={cx + 9}
			y={noteY + layout.noteSize + 3}
			font-size={layout.noteSize}
			class="fill-ink-secondary"
		>
			Arrival and departure
		</text>
	{:else if result.between !== null}
		{@const [from, to] = result.between}
		{@const cx = crossing(from, to)}
		{@const bracketY = layout.bottom - (layout.labelsOutside ? 14 : 22)}
		{@const noteY = stopY + below * 0.32}
		<polyline points={line(0, from)} fill="none" stroke-width="1.5" class="stroke-line-strong" />
		<polyline
			points={line(from, to)}
			fill="none"
			stroke-width="1.5"
			stroke-dasharray="2 5"
			class="stroke-line-strong"
		/>
		<polyline
			points={line(to, points.length - 1)}
			fill="none"
			stroke-width="1.5"
			class="stroke-line-strong"
		/>
		<line
			x1={points[from].x}
			x2={points[to].x}
			y1={bracketY}
			y2={bracketY}
			class="stroke-ink-primary"
		/>
		<line
			x1={points[from].x}
			x2={points[from].x}
			y1={bracketY - 5}
			y2={bracketY + 5}
			class="stroke-ink-primary"
		/>
		<line
			x1={points[to].x}
			x2={points[to].x}
			y1={bracketY - 5}
			y2={bracketY + 5}
			class="stroke-ink-primary"
		/>
		<text
			x={(points[from].x + points[to].x) / 2}
			y={bracketY - 8}
			text-anchor="middle"
			font-size={layout.noteSize}
			class="fill-ink-primary"
		>
			{layout.gapLabel(clock(pings[to].seconds - pings[from].seconds))}
		</text>
		<circle
			{cx}
			cy={stopY}
			r={layout.pingRadius + 1.5}
			stroke-width="2"
			stroke-dasharray="3 2"
			class="fill-surface-page stroke-ink-muted"
		/>
		<text x={cx + 10} y={noteY} font-size={layout.noteSize} class="fill-ink-primary font-semibold">
			No time
		</text>
		<text
			x={cx + 10}
			y={noteY + layout.noteSize + 3}
			font-size={layout.noteSize}
			class="fill-ink-secondary"
		>
			The stop's times are null
		</text>
	{/if}

	{#each points as point, index (index)}
		{#if used.has(index)}
			<circle
				cx={point.x}
				cy={point.y}
				r={layout.pingRadius + 1}
				stroke-width="2"
				class="fill-accent stroke-surface-page"
			/>
		{:else}
			<circle cx={point.x} cy={point.y} r={layout.pingRadius} class="fill-ink-primary" />
		{/if}
	{/each}

	{#if result.method === 'interpolated'}
		<circle
			cx={x(result.time)}
			cy={stopY}
			r={layout.pingRadius + 1.5}
			stroke-width="2"
			class="fill-surface-page stroke-accent"
		/>
	{/if}
</svg>
