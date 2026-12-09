<script lang="ts">
	import { resolve } from '$app/paths';
	import { DOC_GROUPS, pagesInGroup } from './pages.ts';

	let { currentSlug }: { currentSlug: string } = $props();

	function linkClass(isCurrent: boolean): string {
		return isCurrent
			? 'font-medium text-accent'
			: 'text-ink-secondary transition-colors hover:text-ink-primary';
	}
</script>

<nav aria-label="Documentation" class="flex flex-col text-[0.9375rem] lg:text-sm">
	<a
		href={resolve('/docs')}
		aria-current={currentSlug === '' ? 'page' : undefined}
		class={[
			'py-2.5 font-medium lg:py-1',
			currentSlug === '' ? 'text-accent' : 'text-ink-primary hover:text-accent'
		]}
	>
		Overview
	</a>
	{#each DOC_GROUPS as group (group)}
		<h2
			class="mt-4 mb-1 font-sans! text-[0.6875rem] font-semibold tracking-widest text-ink-muted uppercase lg:mt-7 lg:mb-2.5"
		>
			{group}
		</h2>
		<ul>
			{#each pagesInGroup(group) as doc (doc.slug)}
				<li>
					<a
						href={resolve('/docs/[slug]', { slug: doc.slug })}
						aria-current={currentSlug === doc.slug ? 'page' : undefined}
						class={['block py-2.5 lg:py-1.25', linkClass(currentSlug === doc.slug)]}
					>
						{doc.navTitle ?? doc.title}
					</a>
				</li>
			{/each}
		</ul>
	{/each}
</nav>
