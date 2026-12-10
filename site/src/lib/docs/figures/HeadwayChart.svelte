<script lang="ts">
	import { MAX_GAP_SECONDS, type Ping } from './stop-timing.ts';
	import {
		describe,
		HEADWAY_SPAN_SECONDS,
		HEADWAY_STOP_FEET,
		minutesText,
		timeOfDay,
		type HeadwayExample
	} from './headway-examples.ts';
	import type { Bus } from './headways.ts';
	import {
		headwayTicks,
		headwayX,
		headwayY,
		type HeadwayChartLayout
	} from './headway-chart-layout.ts';

	let { layout, example }: { layout: HeadwayChartLayout; example: HeadwayExample } = $props();

	const end = $derived(example.start + HEADWAY_SPAN_SECONDS);
	const stopY = $derived(y(HEADWAY_STOP_FEET));
	const bracketY = $derived(layout.bottom + layout.bracketDrop);
	const lineHeight = $derived(layout.noteSize + 3);
	const morning = $derived(example.start < 12 * 3600);

	function x(seconds: number): number {
		return headwayX(layout, example.start, seconds);
	}

	function y(feet: number): number {
		return headwayY(layout, feet);
	}

	function points(pings: readonly Ping[]): string {
		return pings.map((ping) => `${x(ping.seconds)},${y(ping.feet)}`).join(' ');
	}

	/** The bus's pings inside the chart, in runs split wherever the pings are too far apart to time a stop. */
	function runs(bus: Bus): { pings: Ping[]; gap: boolean }[] {
		const shown = bus.pings.filter((ping) => ping.seconds >= example.start && ping.seconds <= end);
		const result: { pings: Ping[]; gap: boolean }[] = [{ pings: [shown[0]], gap: false }];
		for (let index = 1; index < shown.length; index += 1) {
			const before = shown[index - 1];
			const ping = shown[index];
			if (ping.seconds - before.seconds > MAX_GAP_SECONDS) {
				result.push({ pings: [before, ping], gap: true }, { pings: [ping], gap: false });
			} else {
				result[result.length - 1].pings.push(ping);
			}
		}
		return result;
	}

	function lastShown(bus: Bus): Ping {
		const shown = bus.pings.filter((ping) => ping.seconds <= end);
		return shown[shown.length - 1];
	}
</script>

<svg
	role="img"
	aria-label={describe(example)}
	viewBox="0 0 {layout.width} {layout.height}"
	class="block h-auto w-full font-sans"
>
	<text x={layout.left} y="12" class="fill-ink-muted text-[11px]">Feet along the route</text>
	<line
		x1={layout.left}
		x2={layout.right}
		y1={y(layout.maxFeet)}
		y2={y(layout.maxFeet)}
		class="stroke-line-subtle"
	/>
	{#each [0, layout.maxFeet] as feet (feet)}
		<text x={layout.left - 8} y={y(feet) + 4} text-anchor="end" class="fill-ink-muted text-[11px]">
			{feet.toLocaleString('en-US')}{layout.unitOnTop && feet > 0 ? ' ft' : ''}
		</text>
	{/each}
	<line
		x1={layout.left}
		x2={layout.right}
		y1={stopY}
		y2={stopY}
		stroke-dasharray="3 4"
		class="stroke-ink-muted"
	/>
	<text
		x={layout.left - 8}
		y={stopY + 4}
		text-anchor="end"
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
	{#each headwayTicks(layout, example.start) as seconds (seconds)}
		<text
			x={x(seconds)}
			y={layout.bottom + 16}
			text-anchor="middle"
			class="fill-ink-muted text-[11px]"
		>
			{timeOfDay(seconds)}
		</text>
	{/each}
	<text x={layout.right} y={layout.height - 4} text-anchor="end" class="fill-ink-muted text-[11px]">
		Time of day, {morning ? 'a.m.' : 'p.m.'}
	</text>

	{#each example.rows as row (row.bus)}
		{#if row.departure === null}
			{@const [from, to] = row.window}
			{@const [first, second] = layout.untimedNote(row.bus)}
			{@const left = layout.untimedNoteSide === 'left'}
			{@const noteX = left ? x(from) - 6 : x(to) + 6}
			<rect
				x={x(from)}
				y={stopY - 8}
				width={x(to) - x(from)}
				height="16"
				fill-opacity="0.18"
				stroke-dasharray="2 2"
				class="fill-accent stroke-accent"
			/>
			<text
				x={noteX}
				y={stopY - 30}
				text-anchor={left ? 'end' : 'start'}
				font-size={layout.noteSize}
				class="fill-accent font-semibold"
			>
				<tspan x={noteX}>{first}</tspan>
				<tspan x={noteX} dy={lineHeight}>{second}</tspan>
			</text>
		{/if}
	{/each}

	{#each example.buses as bus (bus.name)}
		{#each runs(bus) as run, index (index)}
			<polyline
				points={points(run.pings)}
				fill="none"
				stroke-width={bus.sameDate && !run.gap ? 1.75 : 1.5}
				stroke-dasharray={run.gap ? '2 4' : bus.sameDate ? undefined : '6 4'}
				class={bus.sameDate ? 'stroke-ink-primary' : 'stroke-line-strong'}
			/>
			{#if run.gap}
				{#each run.pings as ping (ping.seconds)}
					<circle cx={x(ping.seconds)} cy={y(ping.feet)} r="3.5" class="fill-ink-primary" />
				{/each}
			{/if}
		{/each}
		{@const last = lastShown(bus)}
		<text
			x={x(last.seconds) + 5}
			y={y(last.feet) + 4}
			font-size={layout.noteSize}
			class={['font-semibold', bus.sameDate ? 'fill-ink-primary' : 'fill-ink-muted']}
		>
			{bus.name}
		</text>
		{#if !bus.sameDate}
			{@const ping = bus.pings[14]}
			<text
				x={x(ping.seconds) - 8}
				y={y(ping.feet)}
				text-anchor="end"
				font-size={layout.noteSize}
				class="fill-ink-secondary"
			>
				<tspan x={x(ping.seconds) - 8} class="font-semibold">{layout.otherDateNote[0]}</tspan>
				<tspan x={x(ping.seconds) - 8} dy={lineHeight}>{layout.otherDateNote[1]}</tspan>
			</text>
		{/if}
	{/each}

	{#each example.rows as row (row.bus)}
		{#if row.departure !== null}
			<line
				x1={x(row.departure)}
				x2={x(row.departure)}
				y1={stopY}
				y2={bracketY}
				stroke-dasharray="1 3"
				class="stroke-line-strong"
			/>
			{#if row.previous !== null}
				{@const from = x(row.previous) + 3}
				{@const to = x(row.departure) - 3}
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

	{#each example.rows as row (row.bus)}
		{#if row.departure !== null}
			<circle
				cx={x(row.departure)}
				cy={stopY}
				r={layout.dotRadius}
				stroke-width="2"
				class="fill-accent stroke-surface-page"
			/>
		{/if}
	{/each}
</svg>
