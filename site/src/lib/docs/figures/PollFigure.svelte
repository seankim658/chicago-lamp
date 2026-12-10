<script lang="ts">
	/**
	 * Two minutes of Bus Tracker polls: each poll's calls drawn from when they
	 * were asked to when CTA answered, with one tab each for a normal minute, a
	 * failed call that is retried, and a poll slow enough that the next one is
	 * skipped. The chart is drawn twice, once for phones and once for wider
	 * screens, and the page shows one.
	 */
	import { clock } from './stop-timing.ts';
	import { POLL_EXAMPLES } from './poll-examples.ts';
	import { POLL_COMPACT, POLL_WIDE } from './poll-chart-layout.ts';
	import { coverageOf } from './polls.ts';
	import PollChart from './PollChart.svelte';

	let selectedId = $state(POLL_EXAMPLES[0].id);

	const example = $derived(
		POLL_EXAMPLES.find((item) => item.id === selectedId) ?? POLL_EXAMPLES[0]
	);
</script>

<figure
	class="not-prose my-10 border-t border-b border-t-ink-primary border-b-line-subtle pt-5 pb-4 sm:pt-6"
>
	<figcaption>
		<span
			class="block font-serif text-xl leading-snug font-semibold text-ink-primary sm:text-[1.375rem]"
		>
			Two minutes of polls
		</span>
		<span class="mt-1.5 block text-sm leading-normal text-ink-secondary">
			Each bar is one call to Bus Tracker, from when it was asked to when CTA answered.
		</span>
	</figcaption>

	<div
		role="group"
		aria-label="Example"
		class="mt-4 grid grid-cols-3 gap-0.5 rounded-full bg-surface-sunken p-0.75 sm:inline-flex"
	>
		{#each POLL_EXAMPLES as item (item.id)}
			<button
				type="button"
				aria-pressed={item.id === selectedId}
				onclick={() => (selectedId = item.id)}
				class={[
					'min-h-10 cursor-pointer rounded-full px-1 text-[0.8125rem] whitespace-nowrap sm:px-4 sm:text-sm',
					item.id === selectedId
						? 'bg-surface-raised font-medium text-ink-primary shadow-sm'
						: 'text-ink-secondary hover:text-ink-primary'
				]}
			>
				<span class="sm:hidden">{item.shortLabel}</span>
				<span class="hidden sm:inline">{item.label}</span>
			</button>
		{/each}
	</div>

	<ul
		aria-label="Key"
		class="mt-4 flex flex-wrap gap-x-4.5 gap-y-2 text-[0.8125rem] leading-snug text-ink-secondary"
	>
		<li class="flex items-center gap-1.5">
			<span aria-hidden="true" class="block h-1 w-4 rounded-[1px] bg-ink-primary"></span>
			An answered call
		</li>
		<li class="flex items-center gap-1.5">
			<span aria-hidden="true" class="block h-1 w-4 rounded-[1px] bg-accent"></span>
			A failed call
		</li>
		<li class="flex items-center gap-1.5">
			<span aria-hidden="true" class="block h-3.5 w-px bg-line-default"></span>
			A poll's time
		</li>
	</ul>

	<div class="mt-4 max-w-[26rem] md:hidden">
		<PollChart layout={POLL_COMPACT} {example} />
	</div>
	<div class="mt-4 hidden md:block">
		<PollChart layout={POLL_WIDE} {example} />
	</div>

	<table aria-live="polite" class="mt-3.5 w-full border-collapse text-sm">
		<caption class="sr-only">What the coverage log holds for each poll</caption>
		<thead>
			<tr class="border-y border-line-subtle">
				<th
					scope="col"
					class="w-18 py-2 text-left text-[0.6875rem] font-semibold tracking-wider text-ink-muted uppercase"
				>
					Poll
				</th>
				<th
					scope="col"
					class="py-2 text-left text-[0.6875rem] font-semibold tracking-wider text-ink-muted uppercase"
				>
					Coverage log
				</th>
			</tr>
		</thead>
		<tbody>
			{#each example.polls as poll (poll.time)}
				<tr class="border-b border-line-subtle">
					<td class="py-2.25 font-mono text-ink-primary">{clock(poll.time)}</td>
					<td
						class={[
							'py-2.25',
							poll.calls.length === 0 ? 'font-semibold text-accent' : 'text-ink-secondary'
						]}
					>
						{coverageOf(poll)}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="mt-3.5 text-xs text-ink-muted">
		Made-up calls, drawn to show the rule. Not measured data.
	</p>
</figure>
