<script lang="ts">
	/**
	 * The data page, which lists every published file from the manifest.
	 *
	 * The page is built empty and fetches the manifest when it opens, so it
	 * shows last night's files without the site being rebuilt.
	 */
	import { onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import { coverageWeeks, monthSummaries, RECENT_DAYS, splitRecent } from '#lib/data/archive.ts';
	import { chicagoTime, dateSpan } from '#lib/data/format.ts';
	import { DATA_URL, loadManifest, MANIFEST_URL, type ManifestResult } from '#lib/data/load.ts';
	import { serviceDates } from '#lib/data/manifest.ts';
	import CoverageCalendar from '#lib/data/ui/CoverageCalendar.svelte';
	import CoverageLegend from '#lib/data/ui/CoverageLegend.svelte';
	import DateTable from '#lib/data/ui/DateTable.svelte';
	import MonthList from '#lib/data/ui/MonthList.svelte';
	import QueryExample from '#lib/data/ui/QueryExample.svelte';

	const CALENDARS = [
		{ mode: 'bus', label: 'Bus' },
		{ mode: 'rail', label: 'Rail' }
	] as const;

	let result = $state<ManifestResult | null>(null);

	const manifest = $derived(result?.ok ? result.manifest : null);
	const dates = $derived(manifest ? serviceDates(manifest) : []);
	const newest = $derived(dates[0]?.date ?? '');
	const split = $derived(splitRecent(dates));
	const newestBus = $derived(dates.find((date) => date.busEvents !== null)?.busEvents ?? null);

	onMount(() => {
		const controller = new AbortController();
		loadManifest(fetch, controller.signal)
			.then((loaded) => (result = loaded))
			.catch((error: unknown) => {
				if (!controller.signal.aborted) throw error;
			});
		return () => controller.abort();
	});
</script>

<svelte:head>
	<title>Data · Chicago LAMP</title>
	<meta
		name="description"
		content="Daily Parquet files of observed CTA bus and 'L' stop events, with coverage for each date."
	/>
</svelte:head>

<div class="mx-auto flex max-w-[82.5rem] flex-col gap-12 px-6 pt-14 pb-18 sm:px-12">
	<section class="flex flex-wrap items-end justify-between gap-10">
		<div class="max-w-[42.5rem] flex-[1_1_32rem]">
			<h1 class="text-[2.75rem] leading-none sm:text-[4rem]">Data</h1>
			<p class="mt-4 text-lg leading-relaxed text-ink-secondary sm:text-xl">
				Each service date has one Parquet file of stop events per mode, and one of trip coverage.
				The newest three dates are rebuilt every night, so those files can change.
			</p>
		</div>
		{#if manifest && dates.length > 0}
			<dl class="grid flex-[0_1_28rem] grid-cols-3 gap-8">
				<div>
					<dt class="text-xs text-ink-muted">Service dates</dt>
					<dd class="mt-1.5 text-lg font-medium">{dateSpan(dates.at(-1)!.date, newest)}</dd>
				</div>
				<div>
					<dt class="text-xs text-ink-muted">Files</dt>
					<dd class="mt-1.5 text-lg font-medium tabular-nums">{manifest.files.length}</dd>
				</div>
				<div>
					<dt class="text-xs text-ink-muted">Updated</dt>
					<dd class="mt-1.5 text-lg font-medium">{chicagoTime(manifest.generatedAt)}</dd>
				</div>
			</dl>
		{/if}
	</section>

	{#if result === null}
		<p class="text-ink-secondary" aria-live="polite">Loading the list of files…</p>
	{:else if !result.ok}
		<div class="rounded-[10px] border border-line-default bg-surface-raised px-6 py-5" role="alert">
			<p class="font-medium">The file list could not be loaded.</p>
			<p class="mt-1 text-sm text-ink-secondary">{result.reason}</p>
			<p class="mt-3 text-sm">
				Files are served from <a href={DATA_URL} rel="external" class="text-accent hover:underline">
					{DATA_URL}
				</a>
				and listed in
				<a href={MANIFEST_URL} rel="external" class="text-accent hover:underline">index.json</a>.
			</p>
		</div>
	{:else if manifest}
		<section class="flex flex-wrap gap-6">
			{#if newestBus}
				<div class="min-w-0 flex-[1_1_35rem]">
					<QueryExample path={newestBus.path} />
				</div>
			{/if}
			<div class="flex flex-[1_1_20rem] flex-col gap-4">
				<div class="rounded-[10px] border border-line-default bg-surface-raised px-6 py-5">
					<h2 class="mb-2 font-sans text-sm font-semibold">Data source</h2>
					<p class="text-sm leading-relaxed text-ink-secondary">{manifest.notice}</p>
				</div>
				<div class="rounded-[10px] border border-line-default bg-surface-raised px-6 py-5">
					<h2 class="mb-2.5 font-sans text-sm font-semibold">Reference</h2>
					<ul class="flex flex-col gap-2 text-sm">
						<li>
							<a
								href={resolve('/docs/[slug]', { slug: 'data-dictionary' })}
								class="text-accent hover:underline"
							>
								Data dictionary
							</a>: columns and time methods
						</li>
						<li>
							<a
								href={resolve('/docs/[slug]', { slug: 'missing-data' })}
								class="text-accent hover:underline"
							>
								Missing data
							</a>: how coverage is counted
						</li>
						<li>
							<a href="{DATA_URL}/NOTICE.txt" rel="external" class="text-accent hover:underline">
								NOTICE.txt
							</a>
							and
							<a href={MANIFEST_URL} rel="external" class="text-accent hover:underline">
								index.json
							</a>
						</li>
					</ul>
				</div>
			</div>
		</section>

		{#if dates.length === 0}
			<p class="text-ink-secondary">No files published.</p>
		{:else}
			<section class="flex flex-col gap-4">
				<div class="flex flex-wrap items-baseline justify-between gap-3">
					<h2 class="text-4xl">Last {RECENT_DAYS} days</h2>
					<p class="text-sm text-ink-secondary">
						Coverage is the percentage of scheduled polls that succeeded during the date's service
						hours.
					</p>
				</div>
				<div class="overflow-hidden rounded-[10px] border border-line-default bg-surface-raised">
					<DateTable dates={split.recent} {newest} />
				</div>
				<p class="max-w-[47.5rem] text-[0.8125rem] leading-relaxed text-ink-muted">
					Bus service dates run from 3 a.m. to 3 a.m. Chicago time. Rail service dates run from
					midnight to midnight. Trips files count scheduled, seen and cancelled trips by route,
					direction and 3-hour block. Rail trips files exclude the Yellow Line. Times are UTC in the
					files and Chicago time on this page.
				</p>
			</section>

			<section class="flex flex-col gap-4">
				<div class="flex flex-wrap items-baseline justify-between gap-3">
					<h2 class="text-4xl">Coverage by date</h2>
					<p class="text-sm text-ink-secondary">
						Shaded by the lowest coverage among the mode's feeds.
					</p>
				</div>
				<div
					class="flex flex-col gap-8 rounded-[10px] border border-line-default bg-surface-raised p-6"
				>
					{#each CALENDARS as calendar (calendar.mode)}
						<div>
							<h3 class="mb-3 text-sm font-semibold">{calendar.label}</h3>
							<CoverageCalendar
								weeks={coverageWeeks(dates, calendar.mode)}
								label={calendar.label}
							/>
						</div>
					{/each}
					<CoverageLegend />
				</div>
			</section>

			{#if split.older.length > 0}
				<section class="flex flex-col gap-4">
					<h2 class="text-4xl">Earlier months</h2>
					<MonthList months={monthSummaries(split.older)} {newest} />
				</section>
			{/if}
		{/if}
	{/if}
</div>
