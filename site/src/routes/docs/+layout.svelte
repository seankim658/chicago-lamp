<script lang="ts">
	import type { Snippet } from 'svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { DOC_GROUPS, findDocPage, neighboursOf, pagesInGroup } from '#lib/docs/pages.ts';
	import TableOfContents from '#lib/docs/TableOfContents.svelte';
	import '#lib/docs/prose.css';

	let { children }: { children: Snippet } = $props();

	let contentEl = $state<HTMLElement | null>(null);

	const currentSlug = $derived(page.params.slug ?? '');
	const currentPage = $derived(findDocPage(currentSlug));
	const neighbours = $derived(neighboursOf(currentSlug));
	const title = $derived(
		currentPage ? `${currentPage.title} · Docs · Chicago LAMP` : 'Docs · Chicago LAMP'
	);
	const description = $derived(currentPage?.description ?? 'Documentation for Chicago LAMP.');
</script>

<svelte:head>
	<title>{title}</title>
	<meta name="description" content={description} />
</svelte:head>

{#snippet docLink(slug: string, label: string, classes: string)}
	<a
		href={resolve('/docs/[slug]', { slug })}
		aria-current={currentSlug === slug ? 'page' : undefined}
		class={classes}
	>
		{label}
	</a>
{/snippet}

{#snippet sidebarNav()}
	<nav aria-label="Documentation">
		<a
			href={resolve('/docs')}
			aria-current={currentSlug === '' ? 'page' : undefined}
			class={`mb-6 block text-sm transition-colors ${
				currentSlug === '' ? 'font-medium text-accent' : 'text-ink-secondary hover:text-ink-primary'
			}`}
		>
			Documentation home
		</a>
		{#each DOC_GROUPS as group (group)}
			<div class="mb-6">
				<h2 class="mb-2 text-xs font-medium tracking-wider text-ink-muted uppercase">{group}</h2>
				<ul class="space-y-0.5">
					{#each pagesInGroup(group) as doc (doc.slug)}
						<li>
							{@render docLink(
								doc.slug,
								doc.title,
								`block border-l-2 py-1 pl-3 text-sm transition-colors ${
									currentSlug === doc.slug
										? 'border-accent font-medium text-accent'
										: 'border-transparent text-ink-secondary hover:text-ink-primary'
								}`
							)}
						</li>
					{/each}
				</ul>
			</div>
		{/each}
	</nav>
{/snippet}

<div class="mx-auto w-full max-w-3xl px-6 py-10 sm:px-12 lg:max-w-[82.5rem]">
	<div
		class="lg:grid lg:grid-cols-[15rem_minmax(0,1fr)] lg:items-start lg:gap-12 xl:grid-cols-[15rem_minmax(0,1fr)_13rem]"
	>
		<details
			class="mb-6 rounded-lg border border-line-subtle bg-surface-sunken px-4 py-2 lg:hidden"
		>
			<summary class="cursor-pointer text-sm font-medium text-ink-primary">
				Documentation menu
			</summary>
			<div class="mt-4">
				{@render sidebarNav()}
			</div>
		</details>

		<aside class="hidden lg:sticky lg:top-10 lg:block">
			{@render sidebarNav()}
		</aside>

		<div class="min-w-0">
			<div class="max-w-[70ch]" class:docs-prose={!!currentPage} bind:this={contentEl}>
				{@render children()}
			</div>

			{#if currentPage}
				<nav
					class="mt-16 flex justify-between gap-4 border-t border-line-subtle pt-6 text-sm"
					aria-label="Pagination"
				>
					{#if neighbours.previous}
						<a
							href={resolve('/docs/[slug]', { slug: neighbours.previous.slug })}
							class="flex max-w-[15rem] flex-col text-ink-secondary hover:text-ink-primary"
						>
							<span class="text-xs tracking-wider text-ink-muted uppercase">Previous</span>
							<span class="mt-0.5 font-medium text-ink-primary">{neighbours.previous.title}</span>
						</a>
					{:else}
						<span></span>
					{/if}
					{#if neighbours.next}
						<a
							href={resolve('/docs/[slug]', { slug: neighbours.next.slug })}
							class="flex max-w-[15rem] flex-col text-right text-ink-secondary hover:text-ink-primary"
						>
							<span class="text-xs tracking-wider text-ink-muted uppercase">Next</span>
							<span class="mt-0.5 font-medium text-ink-primary">{neighbours.next.title}</span>
						</a>
					{/if}
				</nav>
			{/if}
		</div>

		<aside class="hidden xl:sticky xl:top-10 xl:block">
			{#if currentPage}
				<TableOfContents {contentEl} slug={currentSlug} />
			{/if}
		</aside>
	</div>
</div>
