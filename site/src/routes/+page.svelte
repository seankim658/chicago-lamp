<script lang="ts">
	import { resolve } from '$app/paths';
	import FilesSection from '#lib/home/FilesSection.svelte';
	import NetworkSection from '#lib/home/NetworkSection.svelte';
	import TrainSection from '#lib/home/TrainSection.svelte';

	const MBTA_LAMP_URL = 'https://performancedata.mbta.com/';
	const TEXT_LINK =
		'py-2 font-semibold underline decoration-accent underline-offset-4 hover:text-accent';
</script>

<svelte:head>
	<title>Chicago LAMP</title>
	<meta
		name="description"
		content="Daily Parquet files of observed CTA bus and 'L' train arrivals, built from CTA's real-time feeds."
	/>
</svelte:head>

<section class="mx-auto max-w-[82.5rem] px-6 pt-8 pb-12 sm:px-12 sm:pt-12">
	<h1 class="text-[clamp(3.25rem,9.6vw,8.625rem)] leading-[0.9] tracking-[-0.01em] text-balance">
		CTA bus and train arrival data
	</h1>
	<div class="mt-8 flex flex-col gap-x-16 gap-y-7 lg:flex-row lg:items-end lg:justify-between">
		<p class="max-w-[38.75rem] text-lg leading-normal sm:text-xl">
			Chicago LAMP polls CTA's real-time feeds, works out when each bus and 'L' train reached each
			stop, and publishes the results as daily Parquet files.
		</p>
		<div class="flex flex-wrap items-center gap-x-7 gap-y-3">
			<a
				href={resolve('/data')}
				class="bg-action px-6 py-3.5 font-semibold text-action-ink hover:bg-action-hover"
			>
				Download data
			</a>
			<a href={resolve('/docs')} class={TEXT_LINK}>Read the docs</a>
		</div>
	</div>
</section>

<TrainSection />

<FilesSection />

<NetworkSection />

<section
	aria-labelledby="background-title"
	class="mx-auto flex max-w-[82.5rem] flex-col gap-x-20 gap-y-6 px-6 py-16 sm:px-12 sm:py-24 lg:flex-row"
>
	<h2
		id="background-title"
		class="text-5xl leading-[0.95] sm:text-6xl lg:w-[27.5rem] lg:flex-none lg:text-7xl"
	>
		Based on the MBTA's LAMP
	</h2>
	<div class="max-w-[38.75rem]">
		<p>
			Chicago LAMP is modelled on the MBTA's LAMP (Lightweight Application for Measuring
			Performance). It uses LAMP's column names where CTA data allows. It is not affiliated with the
			MBTA or CTA.
		</p>
		<p class="mt-4 flex flex-wrap gap-x-8">
			<a href={MBTA_LAMP_URL} target="_blank" rel="noopener noreferrer" class={TEXT_LINK}>
				MBTA LAMP
			</a>
			<a href={resolve('/docs/[slug]', { slug: 'data-dictionary' })} class={TEXT_LINK}>
				Data dictionary
			</a>
		</p>
	</div>
</section>
