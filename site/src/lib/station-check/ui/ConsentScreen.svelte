<script lang="ts" module>
	/**
	 * The version of the wording below. Change it with the wording, so everyone
	 * who agreed to the old wording is asked again.
	 */
	export const CONSENT_VERSION = '2026-12-08';
</script>

<script lang="ts">
	let { onAgree }: { onAgree: () => void } = $props();

	let agreed = $state(false);
</script>

<div class="flex flex-1 flex-col gap-4 lg:max-w-xl">
	<h1 class="text-3xl leading-tight lg:text-4xl">Help check our train times</h1>
	<p>
		This page records the moment a train stops at your platform. We compare your times with the
		times our archive worked out, to see how close they are.
	</p>
	<p>
		We keep the platform, the line if you pick one, and the time of each tap. We don't keep your
		name or where you are.
	</p>
	<p>
		You send us the file yourself, through a public GitHub issue. Your GitHub account name shows on
		it. We may publish your times and what we learn from them.
	</p>
	<p class="text-sm text-ink-secondary">
		Nothing leaves your phone until you send it. The page works without a signal once it has loaded.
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
		class="h-14 bg-accent text-[17px] font-semibold text-accent-ink hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-50"
	>
		Start
	</button>
	<p class="text-center text-[13px] leading-snug text-ink-secondary">
		Train data is provided by the Chicago Transit Authority. Chicago LAMP is not made or endorsed by
		CTA.
	</p>
</div>
