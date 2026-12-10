<script lang="ts">
	import { clock } from './stop-timing.ts';
	import {
		describe,
		feet,
		secondJourneyStart,
		waitMinutes,
		type JourneyExample
	} from './journey-examples.ts';
	import { fallAt, type PlacedPing } from './journeys.ts';
	import {
		journeyFeetLabel,
		journeyX,
		journeyY,
		timeTicks,
		type JourneyChartLayout
	} from './journey-chart-layout.ts';

	let { layout, example }: { layout: JourneyChartLayout; example: JourneyExample } = $props();

	const placed = $derived(example.placed);
	const pings = $derived(placed.map((item) => item.ping));
	const start = $derived(secondJourneyStart(example));
	const reason = $derived(start === null ? null : placed[start].reasons[0]);
	const glitch = $derived(placed.findIndex((item) => item.glitch));
	const cutX = $derived(start === null ? 0 : (px(start - 1) + px(start)) / 2);
	const lineHeight = $derived(layout.noteSize + 3);

	function x(seconds: number): number {
		return journeyX(layout, example.spans, seconds);
	}

	function y(distance: number): number {
		return journeyY(layout, distance);
	}

	function px(index: number): number {
		return x(pings[index].seconds);
	}

	function py(index: number): number {
		return y(pings[index].feet);
	}

	/** The kept pings, in runs that share a journey and a pattern, as polyline points. */
	function runs(items: readonly PlacedPing[]): { journey: number; points: string }[] {
		const result: { journey: number; points: string }[] = [];
		let previous: PlacedPing | null = null;
		for (const item of items) {
			if (item.behind) {
				continue;
			}
			const point = `${x(item.ping.seconds)},${y(item.ping.feet)}`;
			const same =
				previous !== null &&
				previous.journey === item.journey &&
				previous.ping.pattern === item.ping.pattern;
			if (same) {
				result[result.length - 1].points += ` ${point}`;
			} else {
				result.push({ journey: item.journey, points: point });
			}
			previous = item;
		}
		return result;
	}

	/** Where the axis breaks between two stretches of time. */
	function breaks(): { from: number; to: number }[] {
		return example.spans.slice(1).map(([from], index) => ({
			from: x(example.spans[index][1]) + 4,
			to: x(from) - 4
		}));
	}
</script>

{#snippet note(
	left: number,
	baseline: number,
	title: string,
	lines: readonly string[],
	anchor: string,
	accent: boolean
)}
	<text
		x={left}
		y={baseline}
		text-anchor={anchor}
		font-size={layout.noteSize}
		class={['font-semibold', accent ? 'fill-accent' : 'fill-ink-primary']}
	>
		{title}
	</text>
	{#each lines as line, index (index)}
		<text
			x={left}
			y={baseline + (index + 1) * lineHeight}
			text-anchor={anchor}
			font-size={layout.noteSize}
			class="fill-ink-secondary"
		>
			{line}
		</text>
	{/each}
{/snippet}

<svg
	role="img"
	aria-label={describe(example)}
	viewBox="0 0 {layout.width} {layout.height}"
	class="block h-auto w-full font-sans"
>
	<text x={layout.left} y="12" class="fill-ink-muted text-[11px]">
		Feet along the bus's pattern
	</text>
	{#each layout.feetTicks as distance (distance)}
		{#if distance > 0}
			<line
				x1={layout.left}
				x2={layout.right}
				y1={y(distance)}
				y2={y(distance)}
				class="stroke-line-subtle"
			/>
		{/if}
		<text
			x={layout.left - 8}
			y={y(distance) + 4}
			text-anchor="end"
			class="fill-ink-muted text-[11px]"
		>
			{journeyFeetLabel(layout, distance)}
		</text>
	{/each}

	{#each example.spans as [from, to] (from)}
		<line
			x1={from === example.spans[0][0] ? layout.left : x(from) - 4}
			x2={to === example.spans[example.spans.length - 1][1] ? layout.right : x(to) + 4}
			y1={layout.bottom}
			y2={layout.bottom}
			class="stroke-ink-primary"
		/>
	{/each}
	{#each breaks() as gap (gap.from)}
		{#each [gap.from, gap.to] as mark (mark)}
			<line
				x1={mark - 3}
				x2={mark + 3}
				y1={layout.bottom + 5}
				y2={layout.bottom - 5}
				class="stroke-ink-primary"
			/>
		{/each}
	{/each}
	{#each timeTicks(layout, example.spans) as seconds (seconds)}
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

	{#each runs(placed) as run, index (index)}
		<polyline
			points={run.points}
			fill="none"
			stroke-width="1.5"
			stroke-opacity={run.journey === 0 ? 1 : 0.55}
			class={run.journey === 0 ? 'stroke-line-strong' : 'stroke-accent'}
		/>
	{/each}

	{#if start !== null}
		<line
			x1={cutX}
			x2={cutX}
			y1={layout.labelAbove ? layout.top - 4 : layout.top}
			y2={layout.bottom}
			stroke-width="1.5"
			stroke-dasharray="4 3"
			class="stroke-accent"
		/>
		<text
			x={cutX + 6}
			y={layout.labelAbove ? layout.top - 8 : layout.top + 10}
			font-size={layout.noteSize}
			class="fill-accent font-semibold"
		>
			New journey
		</text>
	{/if}

	{#if start !== null && reason === 'restart'}
		{@render note(
			cutX - 8,
			y(6500),
			`Falls ${feet(fallAt(pings, start))} ft`,
			layout.restartNote,
			'end',
			false
		)}
	{:else if start !== null && reason === 'wait'}
		{@const bracketY = layout.bottom - (layout.labelAbove ? 12 : 16)}
		{@const lines = layout.waitNote(waitMinutes(pings, start))}
		<line
			x1={px(start - 1)}
			x2={px(start)}
			y1={bracketY}
			y2={bracketY}
			class="stroke-ink-primary"
		/>
		{#each [px(start - 1), px(start)] as end (end)}
			<line x1={end} x2={end} y1={bracketY - 5} y2={bracketY + 5} class="stroke-ink-primary" />
		{/each}
		{#each lines as line, index (index)}
			<text
				x={px(start - 1) - 6}
				y={bracketY + 4 - (lines.length - 1 - index) * lineHeight}
				text-anchor="end"
				font-size={layout.noteSize}
				class="fill-ink-primary"
			>
				{line}
			</text>
		{/each}
	{:else if start !== null && reason === 'turn'}
		{@render note(px(1), py(1) + 22, `${pings[0].direction} pattern`, [], 'start', false)}
		{@render note(
			cutX + 10,
			y(7600),
			`${pings[start].direction} pattern`,
			[layout.turnNote],
			'start',
			true
		)}
	{:else if glitch !== -1}
		{@render note(
			px(glitch) + 9,
			py(glitch) + 4 - layout.glitchNoteRaise,
			'GPS error',
			layout.glitchNote,
			'start',
			false
		)}
	{/if}

	{#each placed as item, index (index)}
		{#if item.behind}
			<circle
				cx={px(index)}
				cy={py(index)}
				r={layout.pingRadius}
				stroke-width="1.5"
				class="fill-surface-page stroke-ink-primary"
			/>
		{:else if item.journey === 0}
			<circle cx={px(index)} cy={py(index)} r={layout.pingRadius} class="fill-ink-primary" />
		{:else}
			<circle
				cx={px(index)}
				cy={py(index)}
				r={layout.pingRadius + 0.5}
				stroke-width="1.5"
				class="fill-accent stroke-surface-page"
			/>
		{/if}
	{/each}
</svg>
