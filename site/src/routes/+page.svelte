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
		content="Chicago LAMP records when CTA buses and 'L' trains arrive at their stops, and publishes each day as files anyone can download."
	/>
</svelte:head>

<section class="mx-auto max-w-[82.5rem] px-6 pt-8 pb-12 sm:px-12 sm:pt-12">
	<h1 class="text-[clamp(3.25rem,9.6vw,8.625rem)] leading-[0.9] tracking-[-0.01em] text-balance">
		When the trains and buses really came
	</h1>
	<div class="mt-8 flex flex-col gap-x-16 gap-y-7 lg:flex-row lg:items-end lg:justify-between">
		<p class="max-w-[38.75rem] text-lg leading-normal sm:text-xl">
			Chicago LAMP records when CTA buses and 'L' trains arrive at their stops, and publishes each
			day as files anyone can download.
		</p>
		<div class="flex flex-wrap items-center gap-x-7 gap-y-3">
			<a
				href={resolve('/data')}
				class="bg-action px-6 py-3.5 font-semibold text-action-ink hover:bg-action-hover"
			>
				Get the data
			</a>
			<a href={resolve('/docs')} class={TEXT_LINK}>Read the docs</a>
		</div>
	</div>
</section>

<TrainSection />

<FilesSection />

<NetworkSection />

<section
	aria-labelledby="boston-title"
	class="mx-auto flex max-w-[82.5rem] flex-col gap-x-20 gap-y-6 px-6 py-16 sm:px-12 sm:py-24 lg:flex-row"
>
	<h2
		id="boston-title"
		class="text-5xl leading-[0.95] sm:text-6xl lg:w-[27.5rem] lg:flex-none lg:text-7xl"
	>
		Built on an idea from Boston
	</h2>
	<div class="max-w-[38.75rem]">
		<p>
			The MBTA publishes its own performance data through a project called LAMP, short for
			Lightweight Application for Measuring Performance. This is the same idea for Chicago, run
			independently, and the files share many of LAMP's column names.
		</p>
		<p class="mt-4 flex flex-wrap gap-x-8">
			<a href={MBTA_LAMP_URL} target="_blank" rel="noopener noreferrer" class={TEXT_LINK}>
				Visit the MBTA's LAMP
			</a>
			<a href={resolve('/docs/[slug]', { slug: 'data-dictionary' })} class={TEXT_LINK}>
				See how each time is found
			</a>
		</p>
	</div>
</section>
