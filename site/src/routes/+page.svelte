<script lang="ts">
	import { resolve } from '$app/paths';
</script>

<svelte:head>
	<title>Chicago LAMP</title>
	<meta
		name="description"
		content="An open archive of observed CTA bus and 'L' train stop events, built from CTA's real-time feeds."
	/>
</svelte:head>

<section class="mx-auto max-w-3xl px-6 py-16 sm:py-24">
	<h1 class="font-serif text-5xl font-semibold tracking-tight sm:text-6xl">Chicago LAMP</h1>
	<p class="mt-6 font-serif text-xl leading-relaxed text-ink-secondary">
		An open archive of when CTA buses and 'L' trains actually reached each stop, built from the
		positions CTA's real-time feeds report.
	</p>
	<p class="mt-6 leading-relaxed text-ink-secondary">
		The archive keeps every response the feeds return, and turns each day into files of arrivals,
		departures and travel times for every trip. A time the data can't support is left blank rather
		than guessed, and every time says how it was found.
	</p>

	<div class="mt-10 flex flex-wrap gap-x-8 gap-y-3 text-sm">
		<a
			href={resolve('/docs/[slug]', { slug: 'guide' })}
			class="text-accent underline underline-offset-4 hover:text-accent-hover"
		>
			How the data is made
		</a>
		<a
			href={resolve('/docs/[slug]', { slug: 'data-dictionary' })}
			class="text-accent underline underline-offset-4 hover:text-accent-hover"
		>
			Data dictionary
		</a>
	</div>
</section>
