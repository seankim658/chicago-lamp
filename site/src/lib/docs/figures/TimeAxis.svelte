<script lang="ts">
	/**
	 * A chart's time axis along its bottom edge, broken between stretches of
	 * time, with a label under each tick and a title under the labels.
	 */
	import { spanTicks, spanX, type Span, type SpanAxis } from './spans.ts';

	interface Placement extends SpanAxis {
		readonly bottom: number;
		readonly height: number;
		readonly tickSeconds: number;
	}

	let {
		layout,
		spans,
		label,
		title
	}: {
		layout: Placement;
		spans: readonly Span[];
		label: (seconds: number) => string;
		title: string;
	} = $props();

	function x(seconds: number): number {
		return spanX(layout, spans, seconds);
	}

	/** Each stretch's stretch of axis line, which stops short of the break marks. */
	const segments = $derived(
		spans.map(([from, to], index) => ({
			from: index === 0 ? layout.left : x(from) - 4,
			to: index === spans.length - 1 ? layout.right : x(to) + 4
		}))
	);
	const marks = $derived(
		segments.flatMap((segment, index) => {
			const ends: number[] = [];
			if (index > 0) {
				ends.push(segment.from);
			}
			if (index < segments.length - 1) {
				ends.push(segment.to);
			}
			return ends;
		})
	);
</script>

{#each segments as segment (segment.from)}
	<line
		x1={segment.from}
		x2={segment.to}
		y1={layout.bottom}
		y2={layout.bottom}
		class="stroke-ink-primary"
	/>
{/each}
{#each marks as mark (mark)}
	<line
		x1={mark - 3}
		x2={mark + 3}
		y1={layout.bottom + 5}
		y2={layout.bottom - 5}
		class="stroke-ink-primary"
	/>
{/each}
{#each spanTicks(spans, layout.tickSeconds) as seconds (seconds)}
	<text
		x={x(seconds)}
		y={layout.bottom + 16}
		text-anchor="middle"
		class="fill-ink-muted text-[11px]"
	>
		{label(seconds)}
	</text>
{/each}
<text x={layout.right} y={layout.height - 4} text-anchor="end" class="fill-ink-muted text-[11px]">
	{title}
</text>
