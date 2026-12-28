<script lang="ts">
	import NetworkSection from '#lib/home/NetworkSection.svelte';
	import TrainSection from '#lib/home/TrainSection.svelte';

	const MBTA_LAMP_URL = 'https://performancedata.mbta.com/';
</script>

<svelte:head>
	<title>Chicago LAMP</title>
	<meta
		name="description"
		content="A daily record of CTA bus and 'L' train arrivals. Chicago LAMP is modelled on the MBTA's LAMP project."
	/>
</svelte:head>

<section class="mx-auto max-w-[82.5rem] px-6 py-16 sm:px-12 sm:py-22">
	<div class="max-w-[35rem]">
		<p class="text-xs font-medium text-ink-muted">An open archive of CTA stop events</p>
		<h1 class="mt-5 font-display text-7xl leading-[0.9] sm:text-8xl lg:text-[7.5rem]">
			Chicago LAMP
		</h1>
		<p class="mt-9 text-2xl leading-snug font-medium text-ink-primary sm:text-3xl">
			A daily record of CTA bus and 'L' train arrivals.
		</p>
		<p class="mt-6 max-w-[32.5rem] leading-relaxed text-ink-secondary sm:text-lg">
			Chicago LAMP is modelled on the
			<a
				href={MBTA_LAMP_URL}
				target="_blank"
				rel="noopener noreferrer"
				class="text-ink-primary underline decoration-accent decoration-1 underline-offset-3 hover:text-accent"
			>
				MBTA's LAMP
			</a>
			(Lightweight Application for Measuring Performance) project. LAMP takes real-time data from the
			MBTA network, turns it into performance metrics, and makes the results public for anyone to use.
			This project aims to provide similar data for Chicago transit.
		</p>
	</div>
</section>

<TrainSection />

<NetworkSection />
