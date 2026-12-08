<script lang="ts">
	/** Where the phone's clock check stands, and whether trains can be recorded. */
	import type { ClockStatus } from '../recording-view.ts';

	let { status }: { status: ClockStatus } = $props();

	const calm = $derived(status.kind === 'checked');
</script>

<p
	role="status"
	class={[
		'flex items-start gap-2 border px-3 py-2.5 text-sm leading-snug',
		calm
			? 'border-line-default bg-surface-raised text-feedback-success'
			: 'border-feedback-warning bg-surface-sunken text-ink-primary'
	]}
>
	<svg
		aria-hidden="true"
		viewBox="0 0 16 16"
		class={[
			'mt-0.5 size-4 flex-none fill-none stroke-[1.8]',
			calm ? 'stroke-current' : 'stroke-feedback-warning'
		]}
	>
		<circle cx="8" cy="8" r="6.2" />
		<path d="M8 4.5V8l2.4 1.6" />
	</svg>
	<span>
		{#if status.kind === 'checked'}
			Clock checked {status.ago}.
		{:else if status.kind === 'offline'}
			No signal. Using the clock check from {status.ago}, which is fine. Keep recording.
		{:else if status.kind === 'waiting'}
			Waiting for a signal to check your phone's clock. You can record once it's checked.
		{:else}
			Your phone's clock changed since it was checked. Get a signal so it can be checked again.
		{/if}
	</span>
</p>
