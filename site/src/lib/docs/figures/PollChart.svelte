<script lang="ts">
	import { clock } from './stop-timing.ts';
	import { CALLS_PER_POLL, describePolls, POLL_TIMES, type PollExample } from './poll-examples.ts';
	import { RETRY_WINDOW_SECONDS } from './polls.ts';
	import { pollX, rowY, type PollChartLayout } from './poll-chart-layout.ts';

	let { layout, example }: { layout: PollChartLayout; example: PollExample } = $props();

	const laneBottom = $derived(rowY(layout, CALLS_PER_POLL));
	const axisY = $derived(laneBottom + 22);
	const skipped = $derived(
		new Set(example.polls.filter((poll) => poll.calls.length === 0).map((poll) => poll.time))
	);
	const retried = $derived(example.polls.find((poll) => poll.calls.some((call) => call.retry)));
	const slow = $derived(
		example.polls.find((poll, index) => example.polls[index + 1]?.calls.length === 0)
	);
	const ticks = [0, 30, 60, 90, 120];

	function x(seconds: number): number {
		return pollX(layout, seconds);
	}

	function tickAnchor(seconds: number): 'start' | 'middle' | 'end' {
		if (seconds === 0) {
			return 'start';
		}
		return seconds === layout.maxSeconds ? 'end' : 'middle';
	}
</script>

<svg
	role="img"
	aria-label={describePolls(example)}
	viewBox="0 0 {layout.width} {layout.height}"
	class="block h-auto w-full font-sans"
>
	{#if retried !== undefined}
		<rect
			x={x(retried.time)}
			y={layout.top - 10}
			width={x(retried.time + RETRY_WINDOW_SECONDS) - x(retried.time)}
			height={laneBottom - layout.top + 16}
			class="fill-accent opacity-10"
		/>
		<text
			x={x(retried.time)}
			y={layout.top - 18}
			font-size={layout.noteSize}
			class="fill-accent font-semibold"
		>
			Retries may start until {clock(retried.time + RETRY_WINDOW_SECONDS)}
		</text>
		<text
			x={x(retried.time) + 4}
			y={laneBottom + 14}
			font-size={layout.noteSize}
			class="fill-ink-primary"
		>
			{layout.retryLabel}
		</text>
	{/if}

	{#each POLL_TIMES as time (time)}
		<line
			x1={x(time)}
			x2={x(time)}
			y1={layout.top - 14}
			y2={axisY}
			stroke-dasharray={skipped.has(time) ? '3 3' : undefined}
			class="stroke-line-default"
		/>
	{/each}

	{#each example.polls as poll (poll.time)}
		{#each poll.calls as call, index (index)}
			<rect
				x={x(call.asked)}
				y={rowY(layout, call.row)}
				width={Math.max(x(call.answered) - x(call.asked), 1.5)}
				height={layout.barHeight}
				rx="1"
				class={call.outcome === 'ok' ? 'fill-ink-primary' : 'fill-accent'}
			/>
		{/each}
	{/each}

	{#if slow !== undefined}
		{@const skippedTime = slow.time + 30}
		<text
			x={x(slow.time)}
			y={layout.top - 18}
			font-size={layout.noteSize}
			class="fill-ink-primary font-semibold"
		>
			CTA answers slowly
		</text>
		<text
			x={x(skippedTime) + 6}
			y={laneBottom + 12}
			font-size={layout.noteSize}
			class="fill-accent font-semibold"
		>
			{clock(skippedTime)} poll skipped
		</text>
	{/if}

	<line x1={layout.left} x2={layout.right} y1={axisY} y2={axisY} class="stroke-ink-primary" />
	{#each ticks as seconds (seconds)}
		<text
			x={x(seconds)}
			y={axisY + 16}
			text-anchor={tickAnchor(seconds)}
			class="fill-ink-muted text-[11px]"
		>
			{clock(seconds)}
		</text>
	{/each}
</svg>
