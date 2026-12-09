<script lang="ts">
	import type { Snippet } from 'svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import DocsMenuBar from '#lib/docs/DocsMenuBar.svelte';
	import DocsNav from '#lib/docs/DocsNav.svelte';
	import { findDocPage, neighboursOf } from '#lib/docs/pages.ts';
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

<DocsMenuBar {currentSlug} pageTitle={currentPage?.title ?? 'Overview'} />

{#if currentPage}
	<div class="mx-auto w-full max-w-3xl px-6 pt-8 pb-24 sm:px-12 lg:max-w-[82.5rem] lg:pt-12">
		<div
			class="lg:grid lg:grid-cols-[13.75rem_minmax(0,1fr)] lg:items-start lg:gap-14 xl:grid-cols-[13.75rem_minmax(0,1fr)_12.5rem]"
		>
			<aside class="hidden lg:sticky lg:top-12 lg:block">
				<DocsNav {currentSlug} />
			</aside>

			<div class="min-w-0">
				<p class="text-xs font-medium tracking-widest text-accent uppercase">
					{currentPage.group}
				</p>
				<div class="docs-prose max-w-[42.5rem]" bind:this={contentEl}>
					{@render children()}
				</div>

				<nav
					class="mt-16 flex max-w-[42.5rem] justify-between gap-4 border-t border-line-subtle pt-6 text-sm"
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
			</div>

			<aside class="hidden xl:sticky xl:top-12 xl:block">
				<TableOfContents {contentEl} slug={currentSlug} />
			</aside>
		</div>
	</div>
{:else}
	<div class="mx-auto w-full max-w-[82.5rem] px-6 pt-10 pb-24 sm:px-12 lg:pt-16">
		{@render children()}
	</div>
{/if}
