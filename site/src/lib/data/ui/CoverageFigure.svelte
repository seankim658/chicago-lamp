<script lang="ts">
	/**
	 * One feed's coverage, flagged with a dot when it falls below the warning
	 * line. The dot's space is kept when there is no dot, so figures line up.
	 */
	import { COVERAGE_WARNING_PERCENT } from '../archive.ts';
	import { formatPercent } from '../format.ts';

	/** Null when the file is missing or its coverage couldn't be worked out. */
	let { percent }: { percent: number | null } = $props();

	const flagged = $derived(percent !== null && percent < COVERAGE_WARNING_PERCENT);
</script>

{#if percent === null}
	<span class="text-ink-muted">–</span>
{:else}
	<span class="inline-flex items-center gap-1.5 whitespace-nowrap tabular-nums">
		<span
			class={['size-2 flex-none rounded-full', flagged && 'bg-feedback-warning']}
			aria-hidden="true"
		></span>
		{formatPercent(percent)}
		{#if flagged}<span class="sr-only">(below {COVERAGE_WARNING_PERCENT}%)</span>{/if}
	</span>
{/if}
