<script lang="ts">
	import { resolve } from '$app/paths';
	import RouteMap from '#lib/home/RouteMap.svelte';
	import ThemeToggle from '#lib/ui/ThemeToggle.svelte';

	const REPO_URL = 'https://github.com/seankim658/chicago-lamp';
	const MBTA_LAMP_URL = 'https://performancedata.mbta.com/';
</script>

<svelte:head>
	<title>Chicago LAMP</title>
	<meta
		name="description"
		content="A daily record of CTA bus and 'L' train arrivals. Chicago LAMP is modelled on the MBTA's LAMP project."
	/>
</svelte:head>

<section class="home relative flex min-h-svh flex-col overflow-hidden">
	<!-- The map fades into the page at the top and bottom edges. -->
	<div class="pointer-events-none absolute inset-0" aria-hidden="true">
		<div
			class="absolute inset-x-0 top-0 z-10 h-30 bg-linear-to-b from-surface-page to-transparent"
		></div>
		<div
			class="absolute inset-x-0 bottom-0 z-10 h-40 bg-linear-to-t from-surface-page to-transparent"
		></div>
	</div>

	<div class="relative mx-auto flex w-full max-w-[82.5rem] flex-1 flex-col px-6 sm:px-12">
		<!-- The map is framed by the text's column, so the two keep their places at any width,
		     and draws past the column to the window's edges. It fades behind the text. -->
		<div class="pointer-events-none absolute inset-0" aria-hidden="true">
			<RouteMap />
			<div
				class="absolute inset-0 bg-surface-page/70 md:bg-transparent md:bg-linear-to-r md:from-surface-page md:from-30% md:to-transparent md:to-62% md:opacity-60"
			></div>
			<div
				class="absolute inset-y-0 right-full hidden w-screen bg-surface-page opacity-60 md:block"
			></div>
		</div>

		<header class="relative z-20 flex flex-wrap items-center justify-between gap-4 py-5">
			<a href={resolve('/')} class="font-serif text-xl text-ink-primary hover:text-accent">
				Chicago LAMP
			</a>
			<div class="flex items-center gap-7">
				<nav class="flex items-center gap-6 text-sm" aria-label="Primary">
					<a
						href={resolve('/docs')}
						class="text-ink-secondary transition-colors hover:text-ink-primary"
					>
						Docs
					</a>
					<a
						href={resolve('/docs/[slug]', { slug: 'data-dictionary' })}
						class="hidden text-ink-secondary transition-colors hover:text-ink-primary sm:inline"
					>
						Data dictionary
					</a>
					<a
						href={REPO_URL}
						target="_blank"
						rel="noopener noreferrer"
						class="text-ink-secondary transition-colors hover:text-ink-primary"
					>
						GitHub
					</a>
				</nav>
				<ThemeToggle />
			</div>
		</header>

		<div class="relative z-20 flex max-w-[35rem] flex-1 flex-col justify-center pt-10 pb-30">
			<p class="text-xs font-medium tracking-[0.14em] text-ink-muted uppercase">
				An open archive of CTA stop events
			</p>
			<h1
				class="mt-5 font-serif text-7xl leading-[0.92] font-semibold tracking-[-0.025em] sm:text-8xl lg:text-[7.5rem]"
			>
				Chicago LAMP
			</h1>
			<p class="mt-9 font-serif text-2xl leading-snug text-ink-primary italic sm:text-3xl">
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
	</div>
</section>

<style>
	/* Past 1920 pixels wide, the home page's type and column grow gently, to a quarter
	   larger at 3840. Everything on it is sized in rem, and the map keeps its place against
	   the column, so the text and the map keep their 1080p proportions while the rest of a
	   wide screen shows more of the city. */
	:global(html:has(.home)) {
		font-size: clamp(100%, 100% + (100vw - 1920px) / 480, 125%);
	}
</style>
