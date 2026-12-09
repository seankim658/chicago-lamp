<script lang="ts">
	/**
	 * The bar under the site header on screens too narrow for the docs sidebar.
	 * It names the page and opens the docs menu in place, and the menu closes
	 * again once a link in it is followed.
	 */
	import { afterNavigate } from '$app/navigation';
	import DocsNav from './DocsNav.svelte';

	let { currentSlug, pageTitle }: { currentSlug: string; pageTitle: string } = $props();

	let open = $state(false);

	afterNavigate(() => {
		open = false;
	});
</script>

<div class="border-b border-line-subtle lg:hidden">
	<div class="mx-auto flex max-w-3xl items-center justify-between gap-3 px-6 sm:px-12">
		<p class="min-w-0 truncate text-[0.8125rem] text-ink-muted">
			Docs <span aria-hidden="true">/</span>
			<span class="font-medium text-ink-primary">{pageTitle}</span>
		</p>
		<button
			type="button"
			aria-expanded={open}
			aria-controls="docs-menu"
			onclick={() => (open = !open)}
			class="-mr-2 flex min-h-11 flex-none cursor-pointer items-center gap-1.5 px-2 text-sm font-medium text-ink-primary"
		>
			Menu
			<svg
				aria-hidden="true"
				width="14"
				height="14"
				viewBox="0 0 24 24"
				fill="none"
				stroke="currentColor"
				stroke-width="2"
				stroke-linecap="round"
				stroke-linejoin="round"
				class={['transition-transform', open && 'rotate-180']}
			>
				<path d="M6 9l6 6 6-6" />
			</svg>
		</button>
	</div>
	<div id="docs-menu" hidden={!open} class="border-t border-line-subtle bg-surface-raised">
		<div class="mx-auto max-w-3xl px-6 pt-2 pb-6 sm:px-12">
			<DocsNav {currentSlug} />
		</div>
	</div>
</div>
