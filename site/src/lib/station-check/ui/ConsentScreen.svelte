<script lang="ts" module>
	/**
	 * The version of the wording below. Change it with the wording, so everyone
	 * who agreed to the old wording is asked again.
	 */
	export const CONSENT_VERSION = '2026-12-28';
</script>

<script lang="ts">
	let { onAgree }: { onAgree: () => void } = $props();

	let agreed = $state(false);
</script>

<div class="flex flex-1 flex-col gap-4 lg:max-w-xl">
	<h1 class="text-3xl leading-tight lg:text-4xl">Record train arrivals</h1>
	<p>
		This page records when a train stops at your platform. Recorded times are compared with the
		archive's times to measure their accuracy.
	</p>
	<p>
		The file contains the platform, the line if you pick one, the time of each tap, and how far off
		your phone's clock was. It does not contain your name or your phone's location.
	</p>
	<p>
		You send the file yourself through a public GitHub issue, which shows your GitHub account name.
		Your times and any results from them may be published.
	</p>
	<p class="text-sm text-ink-secondary">
		Recordings stay on your phone until you send them. The page works without a signal once it has
		loaded.
	</p>

	<label
		class="mt-1 flex items-start gap-3 border border-line-default bg-surface-raised p-3.5 leading-snug"
	>
		<input type="checkbox" bind:checked={agreed} class="size-5.5 flex-none accent-accent" />
		<span>I agree that my times can be used and published.</span>
	</label>

	<div class="flex-1"></div>
	<button
		type="button"
		disabled={!agreed}
		onclick={onAgree}
		class="h-14 bg-action text-[17px] font-semibold text-action-ink hover:bg-action-hover disabled:cursor-not-allowed disabled:opacity-50"
	>
		Start
	</button>
	<p class="text-center text-[13px] leading-snug text-ink-secondary">
		Train data is provided by the Chicago Transit Authority. Chicago LAMP is not made or endorsed by
		CTA.
	</p>
</div>
