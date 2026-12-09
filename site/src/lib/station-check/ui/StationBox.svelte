<script lang="ts">
	/** The station being recorded at, with a button that says what it changes. */
	let {
		name,
		detail = null,
		changeLabel,
		onChange
	}: {
		name: string;
		/** A second line, such as how many platforms were chosen. */
		detail?: string | null;
		changeLabel: string;
		onChange: () => void;
	} = $props();

	// Names such as "Belmont (Red/Brown/Purple)" may break after a slash, not inside a word.
	const nameParts = $derived(name.split('/'));
</script>

<div
	class="flex items-center justify-between gap-3 border border-line-default bg-surface-raised px-3 py-2.5"
>
	<div class="flex min-w-0 flex-col gap-0.5">
		{#if detail === null}
			<span class="text-xs font-medium tracking-wider text-ink-secondary uppercase">Station</span>
		{/if}
		<span class="text-[17px] font-semibold break-words">
			{#each nameParts as part, index (index)}{#if index > 0}/<wbr />{/if}{part}{/each}
		</span>
		{#if detail !== null}
			<span class="text-sm text-ink-secondary">{detail}</span>
		{/if}
	</div>
	<button
		type="button"
		onclick={onChange}
		class="flex min-h-11 flex-none items-center border border-line-strong px-3.5 text-[15px] font-medium hover:border-ink-primary"
	>
		{changeLabel}
	</button>
</div>
