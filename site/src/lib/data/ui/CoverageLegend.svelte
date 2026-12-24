<script lang="ts">
	/** What each shade of the coverage calendars means. */
	import { COVERAGE_MEANINGS, type CoverageLevel } from '../archive.ts';
	import CoverageShade from './CoverageShade.svelte';

	const LEGEND = Object.entries(COVERAGE_MEANINGS) as [CoverageLevel, string][];
</script>

<ul class="legend flex flex-wrap gap-x-5 gap-y-2 text-xs text-ink-secondary" aria-label="Legend">
	{#each LEGEND as [level, meaning] (level)}
		<li class="flex items-center gap-1.5">
			<CoverageShade {level} />{meaning}
		</li>
	{/each}
</ul>

<style>
	.legend {
		--cell: 0.75rem;
	}
</style>
