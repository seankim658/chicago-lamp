<script lang="ts">
	/**
	 * A line's name with its official colour beside it. The name is always
	 * shown, so no one has to tell the colours apart.
	 */
	import type { Line } from '../platform-list.ts';

	let { line }: { line: Line } = $props();
</script>

<span class="inline-flex items-center gap-1.5">
	{#if line.color}
		<span
			aria-hidden="true"
			class="size-3 flex-none shadow-[inset_0_0_0_1px_var(--color-swatch-ring)]"
			style:background-color={line.color}
		></span>
	{/if}
	{line.name}
</span>
