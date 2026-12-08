<script lang="ts">
	import { resolve } from '$app/paths';
	import RouteMap from '#lib/home/RouteMap.svelte';
	import ThemeToggle from '#lib/ui/ThemeToggle.svelte';

	const REPO_URL = 'https://github.com/seankim658/chicago-lamp';
</script>

<svelte:head>
	<title>Chicago LAMP</title>
	<meta
		name="description"
		content="An open archive of when every CTA bus and 'L' train actually reached each stop, built from CTA's real-time feeds."
	/>
</svelte:head>

<section class="relative flex flex-col overflow-hidden md:min-h-screen">
	<header
		class="relative z-10 flex flex-wrap items-center justify-between gap-4 px-6 pt-5 sm:px-[6vw]"
	>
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

	<div
		class="pointer-events-none order-last h-[28rem] w-full md:absolute md:top-21 md:right-0 md:bottom-0 md:h-auto md:w-[58%]"
	>
		<RouteMap />
	</div>

	<div
		class="relative flex flex-col justify-center px-6 pt-16 pb-10 sm:px-[6vw] md:flex-1 md:pt-24 md:pb-36"
	>
		<div class="max-w-3xl">
			<p class="text-xs font-medium tracking-[0.14em] text-ink-muted uppercase">
				An open archive of CTA stop events
			</p>
			<h1
				class="mt-5 font-serif text-7xl leading-[0.92] font-semibold tracking-[-0.025em] sm:text-8xl lg:text-[7.5rem]"
			>
				Chicago LAMP
			</h1>
			<p
				class="mt-10 max-w-2xl font-serif text-2xl leading-snug text-ink-primary italic sm:text-3xl"
			>
				When every CTA bus and 'L' train actually reached each stop, kept day by day from the
				positions the city's real-time feeds report.
			</p>
			<p class="mt-7 max-w-xl leading-relaxed text-ink-secondary sm:text-lg">
				Every response the feeds return is kept as it came. Each day becomes files of arrivals,
				departures and travel times, and every time says how it was found.
			</p>
		</div>
	</div>
</section>
