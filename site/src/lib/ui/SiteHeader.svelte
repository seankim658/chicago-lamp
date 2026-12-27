<script lang="ts">
	/**
	 * The header on every page, so the name and links stay in place from page
	 * to page. It scrolls away with the page. A phone shows only the name and
	 * a theme button, and the footer carries the links.
	 */
	import { resolve } from '$app/paths';
	import ThemeButton from './ThemeButton.svelte';
	import ThemeToggle from './ThemeToggle.svelte';

	/** Whether a line divides the header from the page, which the home page's map doesn't need. */
	let { ruled = true }: { ruled?: boolean } = $props();
</script>

<header class={['relative z-20', ruled && 'border-b border-line-subtle']}>
	<div
		class="mx-auto flex h-(--site-header-height) max-w-[82.5rem] items-center justify-between gap-4 px-6 sm:px-12"
	>
		<a
			href={resolve('/')}
			class="font-display text-2xl font-extrabold whitespace-nowrap text-ink-primary hover:text-accent"
		>
			Chicago LAMP
		</a>
		<div class="flex items-center gap-7">
			<nav class="hidden items-center gap-6 text-sm sm:flex" aria-label="Primary">
				<a
					href={resolve('/docs')}
					class="text-ink-secondary transition-colors hover:text-ink-primary"
				>
					Docs
				</a>
				<a
					href={resolve('/data')}
					class="text-ink-secondary transition-colors hover:text-ink-primary"
				>
					Data
				</a>
			</nav>
			<div class="hidden sm:block">
				<ThemeToggle />
			</div>
			<div class="-mr-1.5 sm:hidden">
				<ThemeButton />
			</div>
		</div>
	</div>
</header>
