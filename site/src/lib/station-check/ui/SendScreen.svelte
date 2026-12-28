<script lang="ts">
	/**
	 * How to send the saved file through the GitHub issue form, then clear the
	 * recordings from the phone. Clearing asks once, since it can't be undone.
	 */
	let {
		fileName,
		trainCount,
		onBack,
		onClear
	}: {
		/** The file just saved. */
		fileName: string;
		trainCount: number;
		onBack: () => void;
		onClear: () => void;
	} = $props();

	const FORM_URL =
		'https://github.com/seankim658/chicago-lamp/issues/new?template=station-check.yml';

	const STEPS = [
		'Open the form on GitHub. You need a GitHub account.',
		"Attach the file you just saved. It's in your downloads.",
		'Submit it. The issue is public, and your GitHub account name shows on it.'
	];

	let confirming = $state(false);

	const trains = $derived(`${trainCount} ${trainCount === 1 ? 'train' : 'trains'}`);
	const question = $derived(
		trainCount === 1
			? "Clear the train from this phone? This can't be undone."
			: `Clear all ${trains} from this phone? This can't be undone.`
	);
</script>

<div class="flex flex-1 flex-col gap-4 lg:max-w-xl">
	<button
		type="button"
		onclick={onBack}
		class="flex min-h-11 items-center self-start font-medium text-accent hover:text-accent-hover"
	>
		Back to your recordings
	</button>
	<h1 class="text-3xl leading-tight lg:text-4xl">Send the file</h1>
	<p
		class="flex items-center gap-2 border border-line-default bg-surface-raised px-3 py-2.5 text-sm leading-snug text-feedback-success"
	>
		<svg
			aria-hidden="true"
			viewBox="0 0 16 16"
			class="size-4 flex-none fill-none stroke-current stroke-[1.8]"
		>
			<path d="M3 8.5l3 3 7-7" />
		</svg>
		<span>Saved {fileName}</span>
	</p>

	<ol class="flex flex-col gap-3.5">
		{#each STEPS as step, index (step)}
			<li class="flex gap-3">
				<span
					aria-hidden="true"
					class="flex size-7 flex-none items-center justify-center border border-ink-primary text-sm font-semibold"
				>
					{index + 1}
				</span>
				<span class="leading-normal">{step}</span>
			</li>
		{/each}
	</ol>

	<a
		href={FORM_URL}
		target="_blank"
		rel="noopener noreferrer"
		class="flex h-14 items-center justify-center bg-action text-[17px] font-semibold text-action-ink hover:bg-action-hover"
	>
		Open the GitHub form
	</a>

	<div class="flex-1"></div>
	<section class="flex flex-col gap-2.5 border-t border-line-default pt-4">
		{#if confirming}
			<p class="leading-normal font-medium">{question}</p>
			<div class="flex gap-2.5">
				<button
					type="button"
					onclick={onClear}
					class="h-12 flex-1 bg-feedback-error font-semibold text-surface-page"
				>
					Clear {trains}
				</button>
				<button
					type="button"
					onclick={() => (confirming = false)}
					class="h-12 flex-1 border border-line-default bg-surface-raised font-medium"
				>
					{trainCount === 1 ? 'Keep it' : 'Keep them'}
				</button>
			</div>
		{:else}
			<p class="text-sm leading-normal text-ink-secondary">
				After sending, you can clear these recordings from this phone. This does not affect sent
				files.
			</p>
			<button
				type="button"
				onclick={() => (confirming = true)}
				class="h-12 border border-feedback-error bg-surface-raised font-medium text-feedback-error"
			>
				Clear recordings
			</button>
		{/if}
	</section>
</div>
