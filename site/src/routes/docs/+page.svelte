<script lang="ts">
	import { resolve } from '$app/paths';
	import { DOC_GROUPS, pagesInGroup } from '#lib/docs/pages.ts';
</script>

<div class="space-y-8">
	<h1 class="font-serif text-4xl font-semibold tracking-tight sm:text-5xl">Documentation</h1>

	<p class="text-ink-secondary">
		How the archive is built from CTA's feeds, what each file holds, and what the data can and can't
		tell you.
	</p>

	{#each DOC_GROUPS as group (group)}
		<section class="space-y-4">
			<h2 class="text-2xl">{group}</h2>
			<ul class="list-none space-y-4 p-0">
				{#each pagesInGroup(group) as doc (doc.slug)}
					<li>
						<a
							href={resolve('/docs/[slug]', { slug: doc.slug })}
							class="text-accent underline underline-offset-4"
						>
							{doc.title}
						</a>
						<p class="mt-1 text-ink-secondary">{doc.description}</p>
					</li>
				{/each}
			</ul>
		</section>
	{/each}
</div>
