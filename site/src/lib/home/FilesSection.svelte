<script lang="ts">
	/**
	 * What the published files hold, with the newest day's row counts.
	 *
	 * The counts come from the manifest when the page opens, and are left out
	 * when it can't be read.
	 */
	import { onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import { formatCount, longDate } from '#lib/data/format.ts';
	import { loadManifest } from '#lib/data/load.ts';
	import { serviceDates } from '#lib/data/manifest.ts';
	import QueryExample from '#lib/data/ui/QueryExample.svelte';
	import { newestDay, type PublishedDay } from './newest-day.ts';

	/** A file to query until the newest is known, so the example always works. */
	const EXAMPLE_PATH = 'bus/events/2026-12-23.parquet';
	const TEXT_LINK =
		'py-2 font-semibold underline decoration-accent underline-offset-4 hover:text-accent';

	let day = $state.raw<PublishedDay | null>(null);

	onMount(() => {
		const controller = new AbortController();
		showNewestDay(controller.signal).catch((error: unknown) => {
			if (!controller.signal.aborted) throw error;
		});
		return () => controller.abort();
	});

	async function showNewestDay(signal: AbortSignal): Promise<void> {
		const result = await loadManifest(fetch, signal);
		if (result.ok) {
			day = newestDay(serviceDates(result.manifest));
		} else {
			console.warn(result.reason);
		}
	}
</script>

<section
	aria-labelledby="files-title"
	class="mx-auto flex max-w-[82.5rem] flex-col gap-10 px-6 py-16 sm:px-12 sm:py-26 lg:flex-row lg:gap-20"
>
	<div class="lg:w-[27.5rem] lg:flex-none">
		<h2 id="files-title" class="text-5xl leading-[0.95] sm:text-6xl lg:text-7xl">Daily files</h2>
		<p class="mt-6">
			Each service date has one bus events file and one rail events file. Each row is one stop on
			one observed trip.
			{#if day}
				The files for {longDate(day.date)} have {formatCount(day.busEvents.rows)} bus rows and {formatCount(
					day.railEvents.rows
				)} rail rows.
			{/if}
		</p>
		<p class="mt-4">Times that can't be determined from the feeds are null.</p>
		<p class="mt-5 flex flex-wrap gap-x-8">
			<a href={resolve('/data')} class={TEXT_LINK}>List all dates</a>
			<a href={resolve('/docs/[slug]', { slug: 'data-dictionary' })} class={TEXT_LINK}>
				Data dictionary
			</a>
		</p>
	</div>
	<div class="min-w-0 flex-1">
		<QueryExample path={day?.busEvents.path ?? EXAMPLE_PATH} />
	</div>
</section>
