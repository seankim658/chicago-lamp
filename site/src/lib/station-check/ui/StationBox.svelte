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
</script>

<div
	class="flex items-center justify-between gap-3 border border-line-default bg-surface-raised px-3 py-2.5"
>
	<div class="flex flex-col gap-0.5">
		{#if detail === null}
			<span class="text-xs font-medium tracking-wider text-ink-secondary uppercase">Station</span>
		{/if}
		<span class="text-[17px] font-semibold">{name}</span>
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
