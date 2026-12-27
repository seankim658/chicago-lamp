<script lang="ts">
	/**
	 * A line's name with its official colour beside it. The name is always
	 * shown, so no one has to tell the colours apart.
	 */
	interface Props {
		readonly name: string;
		/** An official colour as `#RRGGBB`, or null when the schedule gives none. */
		readonly color: string | null;
	}

	let { name, color }: Props = $props();
</script>

<span class="inline-flex items-center gap-1.5">
	{#if color}
		<span
			aria-hidden="true"
			class="size-3 flex-none shadow-[inset_0_0_0_1px_var(--color-swatch-ring)]"
			style:background-color={color}
		></span>
	{/if}
	{name}
</span>
