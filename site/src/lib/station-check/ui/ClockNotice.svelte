<script lang="ts">
	/**
	 * Where the phone's clock check stands, and whether trains can be recorded.
	 * The notice keeps the same height in every state, so the tap buttons below
	 * it never move when the check finishes or the signal comes and goes.
	 */
	import type { ClockStatus } from '../recording-view.ts';

	let { status }: { status: ClockStatus } = $props();

	const calm = $derived(status.kind === 'checked' || status.kind === 'checking');
</script>

<p
	role="status"
	class={[
		'flex min-h-[calc(2lh+1.25rem+2px)] items-center gap-2 border px-3 py-2.5 text-sm leading-snug',
		calm
			? 'border-line-default bg-surface-raised text-feedback-success'
			: 'border-feedback-warning bg-surface-sunken text-ink-primary'
	]}
>
	<svg
		aria-hidden="true"
		viewBox="0 0 16 16"
		class={[
			'size-4 flex-none fill-none stroke-[1.8]',
			calm ? 'stroke-current' : 'stroke-feedback-warning'
		]}
	>
		<circle cx="8" cy="8" r="6.2" />
		<path d="M8 4.5V8l2.4 1.6" />
	</svg>
	<span>
		{#if status.kind === 'checked'}
			Clock checked {status.ago}.
		{:else if status.kind === 'checking'}
			Checking your phone's clock…
		{:else if status.kind === 'offline'}
			No signal, which is fine. Clock checked {status.ago}.
		{:else if status.kind === 'waiting'}
			No signal yet. You can record once the clock is checked.
		{:else}
			Your phone's clock changed. Get a signal to check it again.
		{/if}
	</span>
</p>
