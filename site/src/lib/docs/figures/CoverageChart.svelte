<script lang="ts">
	import { describeCoverage, type CoverageExample } from './coverage-examples.ts';
	import {
		columnMiddle,
		columnWidth,
		squareTop,
		type CoverageChartLayout
	} from './coverage-chart-layout.ts';
	import { BLOCK_HOURS, DAY_START_HOUR } from './trip-coverage.ts';

	let { layout, example }: { layout: CoverageChartLayout; example: CoverageExample } = $props();

	const lineHeight = $derived(layout.noteSize + 3);
	const failingIndex = $derived(
		example.failingFrom === null ? null : (example.failingFrom - DAY_START_HOUR) / BLOCK_HOURS
	);

	function range(count: number): number[] {
		return Array.from({ length: count }, (_, index) => index);
	}
</script>

{#snippet note(x: number, y: number, lines: readonly string[], anchor: string, muted: boolean)}
	{#each lines as line, index (index)}
		<text
			{x}
			y={y + index * lineHeight}
			text-anchor={anchor}
			font-size={layout.noteSize}
			class={index === 0
				? ['font-semibold', muted ? 'fill-ink-muted' : 'fill-ink-primary']
				: 'fill-ink-secondary'}
		>
			{line}
		</text>
	{/each}
{/snippet}

<svg
	role="img"
	aria-label={describeCoverage(example)}
	viewBox="0 0 {layout.width} {layout.height}"
	class="block h-auto w-full font-sans"
>
	{#if failingIndex !== null}
		{@const left = layout.left + failingIndex * columnWidth(layout)}
		<rect
			x={left + 2}
			y={layout.shadeTop}
			width={columnWidth(layout) - 4}
			height={layout.base - layout.shadeTop}
			fill-opacity="0.12"
			class="fill-ink-muted"
		/>
		{@render note(columnMiddle(layout, failingIndex), 12, layout.failingNote, 'middle', true)}
	{/if}

	{#each example.blocks as block, index (block.startHour)}
		{@const middle = columnMiddle(layout, index)}
		{@const x = middle - layout.square / 2}
		{@const running = block.scheduled - block.cancelled}
		{#each range(block.scheduled) as position (position)}
			{#if position >= running}
				{@const y = squareTop(layout, position)}
				<rect
					x={x + 0.75}
					y={y + 0.75}
					width={layout.square - 1.5}
					height={layout.square - 1.5}
					rx="2"
					fill="none"
					stroke-width="1.5"
					class="stroke-ink-muted"
				/>
				<line
					x1={x + 2.5}
					y1={y + layout.square - 2.5}
					x2={x + layout.square - 2.5}
					y2={y + 2.5}
					stroke-width="1.5"
					class="stroke-ink-muted"
				/>
				{@render note(
					middle + layout.square / 2 + 6,
					y + layout.square - 3,
					layout.cancelledNote,
					'start',
					true
				)}
			{:else if position < block.seen}
				<rect
					{x}
					y={squareTop(layout, position)}
					width={layout.square}
					height={layout.square}
					rx="2"
					class="fill-accent"
				/>
			{:else}
				<rect
					x={x + 0.75}
					y={squareTop(layout, position) + 0.75}
					width={layout.square - 1.5}
					height={layout.square - 1.5}
					rx="2"
					fill="none"
					stroke-width="1.5"
					class="stroke-ink-primary"
				/>
			{/if}
		{/each}
		{#each range(block.extras) as extra (extra)}
			{@const y = squareTop(layout, block.scheduled + extra) - layout.gap}
			<rect
				x={x + 0.75}
				y={y + 0.75}
				width={layout.square - 1.5}
				height={layout.square - 1.5}
				rx="2"
				stroke-width="1.5"
				stroke-dasharray="2 2"
				fill-opacity="0.6"
				class="fill-line-strong stroke-ink-muted"
			/>
			{#if layout.extraNoteBeside}
				{@render note(
					middle + layout.square / 2 + 6,
					y + layout.square - 3,
					layout.extraNote,
					'start',
					false
				)}
			{:else}
				{@render note(middle, y - 6, layout.extraNote, 'middle', false)}
			{/if}
		{/each}
		{#each range(block.fragments) as fragment (fragment)}
			{@const y = squareTop(layout, block.scheduled + block.extras + fragment) - layout.gap}
			{@const lines = layout.fragmentNote}
			<circle
				cx={middle}
				cy={y + layout.square / 2}
				r={layout.square / 2 - 1.5}
				stroke-width="1.5"
				class="fill-surface-page stroke-ink-primary"
			/>
			{@render note(middle, y - 6 - (lines.length - 1) * lineHeight, lines, 'middle', false)}
		{/each}
		<text
			x={middle}
			y={layout.base + 16}
			text-anchor="middle"
			font-size={layout.noteSize}
			class={['font-semibold', block.seen === running ? 'fill-ink-primary' : 'fill-accent']}
		>
			{layout.countLabel(block.seen, running)}
		</text>
	{/each}

	<line
		x1={layout.left}
		x2={layout.right}
		y1={layout.base + 24}
		y2={layout.base + 24}
		class="stroke-ink-primary"
	/>
	{#each layout.edgeLabels as label, index (index)}
		{@const edge = layout.left + index * columnWidth(layout)}
		<line
			x1={edge}
			x2={edge}
			y1={layout.base + 24}
			y2={layout.base + 29}
			class="stroke-ink-primary"
		/>
		<text
			x={edge}
			y={layout.base + 42}
			text-anchor={index === 0
				? 'start'
				: index === layout.edgeLabels.length - 1
					? 'end'
					: 'middle'}
			class="fill-ink-muted text-[11px]"
		>
			{label}
		</text>
	{/each}
</svg>
