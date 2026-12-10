<script lang="ts">
	/**
	 * A level-two heading of a doc. A step's heading shows its number in the
	 * accent, so the steps stand out from the rest of the page's sections.
	 */
	import type { Snippet } from 'svelte';
	import { page } from '$app/state';
	import { stepWithId, type Step } from './steps.ts';

	let { id, children }: { id?: string; children: Snippet } = $props();

	const step = $derived(stepWithId((page.data.steps ?? []) as readonly Step[], id));
</script>

<h2 {id}>
	{#if step}
		<span class="text-accent">{step.number}.</span>
		{step.title}
	{:else}
		{@render children()}
	{/if}
</h2>
