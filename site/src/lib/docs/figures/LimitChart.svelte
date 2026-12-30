<script lang="ts">
	import {
		describeLimit,
		LIMIT_STOP_FEET,
		wrongAndTrue,
		type LimitExample
	} from './limit-examples.ts';
	import { limitX, limitY, type LimitChartLayout } from './limit-chart-layout.ts';
	import { clock, NEAR_FEET, type Ping } from './stop-timing.ts';

	let { layout, example }: { layout: LimitChartLayout; example: LimitExample } = $props();

	const times = $derived(wrongAndTrue(example));
	const stopY = $derived(y(LIMIT_STOP_FEET));
	const fileFirst = $derived(times.inFile < times.really);
	const early = $derived(example.wrong === 'arrival');
	const reallyLabel = $derived(early ? 'Actual arrival' : 'Actual departure');
	const bracketY = $derived(y(LIMIT_STOP_FEET - NEAR_FEET) + (layout.labelsAbove ? 22 : 26));
	const bracketFrom = $derived(x(Math.min(times.inFile, times.really)));
	const bracketTo = $derived(x(Math.max(times.inFile, times.really)));
	const lineTop = $derived(layout.labelsAbove ? layout.top - 4 : layout.top);
	const labelY = $derived(layout.labelsAbove ? layout.top - 8 : layout.top + 10);

	function x(seconds: number): number {
		return limitX(layout, seconds);
	}

	function y(feet: number): number {
		return limitY(layout, feet);
	}

	function points(corners: readonly Ping[]): string {
		return corners.map((corner) => `${x(corner.seconds)},${y(corner.feet)}`).join(' ');
	}

	/** Where each line's label sits: beside the line, on the side away from the other line. */
	function labelSide(isFile: boolean): { x: number; anchor: 'start' | 'end' } {
		const seconds = isFile ? times.inFile : times.really;
		const right = layout.labelsAbove ? isFile || fileFirst : isFile !== fileFirst;
		return { x: x(seconds) + (right ? 6 : -6), anchor: right ? 'start' : 'end' };
	}
</script>

<svg
	role="img"
	aria-label={describeLimit(example)}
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
			{feet.toLocaleString('en-US')}{layout.unitOnTop && feet === layout.maxFeet ? ' ft' : ''}
		</text>
	{/each}
	<rect
		x={layout.left}
		y={y(LIMIT_STOP_FEET + NEAR_FEET)}
		width={layout.right - layout.left}
		height={y(LIMIT_STOP_FEET - NEAR_FEET) - y(LIMIT_STOP_FEET + NEAR_FEET)}
		class="fill-surface-sunken"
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
		x={layout.right - 4}
		y={y(LIMIT_STOP_FEET - NEAR_FEET) + 14}
		text-anchor="end"
		class="fill-ink-muted text-[11px]"
	>
		{layout.stopLabel}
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

	<polyline
		points={points(example.path)}
		fill="none"
		stroke-width="2"
		stroke-dasharray="5 4"
		class="stroke-line-strong"
	/>

	<line
		x1={x(times.really)}
		x2={x(times.really)}
		y1={lineTop}
		y2={layout.bottom}
		stroke-width="1.5"
		stroke-dasharray="2 3"
		class="stroke-ink-muted"
	/>
	<line
		x1={x(times.inFile)}
		x2={x(times.inFile)}
		y1={lineTop}
		y2={layout.bottom}
		stroke-width="1.5"
		stroke-dasharray="4 3"
		class="stroke-accent"
	/>
	{#each [true, false] as isFile (isFile)}
		{@const side = labelSide(isFile)}
		<text
			x={side.x}
			y={labelY}
			text-anchor={side.anchor}
			font-size={layout.noteSize}
			class={['font-semibold', isFile ? 'fill-accent' : 'fill-ink-muted']}
		>
			{isFile ? layout.fileLabel(example.wrong) : reallyLabel}
		</text>
	{/each}

	<g stroke-width="1.5" class="stroke-accent">
		<line x1={bracketFrom} x2={bracketTo} y1={bracketY} y2={bracketY} />
		<line x1={bracketFrom} x2={bracketFrom} y1={bracketY - 4} y2={bracketY + 4} />
		<line x1={bracketTo} x2={bracketTo} y1={bracketY - 4} y2={bracketY + 4} />
	</g>
	<text
		x={(bracketFrom + bracketTo) / 2}
		y={bracketY + 16}
		text-anchor="middle"
		font-size={layout.noteSize}
		class="fill-accent font-semibold"
	>
		{clock(Math.abs(times.really - times.inFile))}
		{early ? 'early' : 'late'}
	</text>

	<text
		x={x(times.inFile) + 8}
		y={stopY - (layout.labelsAbove ? 26 : 30)}
		font-size={layout.noteSize}
		class="fill-ink-primary font-semibold"
	>
		{early ? layout.jumpNote : layout.frozenNote}
	</text>

	{#each example.pings as ping (ping.seconds)}
		<circle
			cx={x(ping.seconds)}
			cy={y(ping.feet)}
			r={layout.pingRadius}
			stroke-width="1.5"
			class={[
				'stroke-surface-page',
				Math.abs(ping.feet - LIMIT_STOP_FEET) <= NEAR_FEET ? 'fill-accent' : 'fill-ink-primary'
			]}
		/>
	{/each}
</svg>
