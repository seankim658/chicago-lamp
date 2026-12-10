<script lang="ts">
	import { resolve } from '$app/paths';
	import { DOC_GROUPS, pagesInGroup } from '#lib/docs/pages.ts';
	import PipelineFigure from '#lib/docs/PipelineFigure.svelte';
</script>

<p class="text-xs font-medium tracking-widest text-accent uppercase">Documentation</p>
<h1
	class="mt-4 max-w-[51rem] text-4xl leading-[1.08] tracking-tight sm:text-[3.5rem] sm:leading-[1.05]"
>
	How the archive is built, and what it can tell you
</h1>
<p
	class="mt-6 max-w-[40rem] font-serif text-lg leading-normal text-ink-secondary sm:text-[1.3125rem]"
>
	How the archive is built from CTA's feeds, what each file holds, and what the data can and can't
	tell you.
</p>

<div class="mt-16 sm:mt-18">
	<PipelineFigure />
</div>

<div class="mt-20 grid gap-12 md:grid-cols-3">
	{#each DOC_GROUPS as group (group)}
		<section>
			<h2
				class="border-t-2 border-ink-primary pt-3.5 font-sans! text-xs font-semibold tracking-widest uppercase"
			>
				{group}
			</h2>
			<ul class="mt-5 space-y-6">
				{#each pagesInGroup(group) as doc (doc.slug)}
					<li>
						<a
							href={resolve('/docs/[slug]', { slug: doc.slug })}
							class="font-serif text-[1.375rem] leading-snug font-semibold text-ink-primary hover:text-accent"
						>
							{doc.title}
						</a>
						<p class="mt-1.5 text-[0.9375rem] leading-normal text-ink-secondary">
							{doc.description}
						</p>
					</li>
				{/each}
			</ul>
		</section>
	{/each}
</div>
