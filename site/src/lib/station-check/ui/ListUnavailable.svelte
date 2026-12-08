<script lang="ts">
	import type { ListFailure } from '../platform-list.ts';

	let {
		failure,
		savedRecordings,
		retrying,
		lastTriedAt,
		onRetry
	}: {
		failure: ListFailure;
		savedRecordings: number;
		retrying: boolean;
		/** When a retry last failed, or null before the first retry. */
		lastTriedAt: Date | null;
		onRetry: () => void;
	} = $props();

	const ISSUES_URL = 'https://github.com/seankim658/chicago-lamp/issues';

	const WORDING: Record<ListFailure, { heading: string; body: string }> = {
		unreachable: {
			heading: "Can't reach the site",
			body: 'The page needs a signal to load the list of stations. Check your connection, then try again.'
		},
		missing: {
			heading: 'No station list yet',
			body: "This copy of the site was built without its list of stations, which happens when CTA's schedule can't be downloaded. The next build of the site should bring it back."
		},
		invalid: {
			heading: "The station list can't be read",
			body: 'The list of stations on this copy of the site is damaged. The next build of the site should fix it.'
		}
	};

	const wording = $derived(WORDING[failure]);
	const triedAt = $derived(
		lastTriedAt?.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', second: '2-digit' })
	);
</script>

<div class="flex flex-1 flex-col gap-4 lg:max-w-xl">
	<svg
		aria-hidden="true"
		viewBox="0 0 24 24"
		class="size-10 fill-none stroke-feedback-warning stroke-[1.5]"
		stroke-linecap="round"
		stroke-linejoin="round"
	>
		<circle cx="12" cy="12" r="9.5" />
		<path d="M12 7.5v5.5M12 16.25v.25" />
	</svg>
	<h1 class="text-3xl leading-tight lg:text-4xl">{wording.heading}</h1>
	<p>{wording.body}</p>

	{#if savedRecordings > 0}
		<p class="border border-line-default bg-surface-raised p-3.5 leading-snug">
			Your {savedRecordings}
			{savedRecordings === 1 ? 'recording is' : 'recordings are'} still saved on this phone.
		</p>
	{/if}

	<div class="flex-1"></div>
	<p aria-live="polite" class="min-h-5 text-center text-sm text-ink-secondary">
		{#if triedAt && !retrying}
			Still not loading. Last tried at {triedAt}.
		{/if}
	</p>
	<button
		type="button"
		onclick={onRetry}
		disabled={retrying}
		aria-busy={retrying}
		class="h-14 bg-accent text-[17px] font-semibold text-accent-ink hover:bg-accent-hover disabled:cursor-wait disabled:opacity-60"
	>
		{retrying ? 'Trying again…' : 'Try again'}
	</button>
	<p class="text-center text-sm text-ink-secondary">
		Still stuck?
		<a
			href={ISSUES_URL}
			target="_blank"
			rel="noopener noreferrer"
			class="font-medium text-accent hover:text-accent-hover"
		>
			Tell us on GitHub
		</a>.
	</p>
</div>
