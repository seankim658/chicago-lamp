<script lang="ts">
	import { resolve } from '$app/paths';
	import ThemeToggle from './ThemeToggle.svelte';
</script>

<header
	class="fixed inset-x-0 top-0 z-30 border-b border-line-subtle bg-surface-page/85 backdrop-blur-sm"
>
	<div class="mx-auto flex max-w-6xl items-center justify-between px-6 py-1.5 sm:px-8">
		<a href={resolve('/')} class="font-serif text-xl text-ink-primary hover:text-accent">
			Chicago LAMP
		</a>
		<div class="flex items-center gap-6">
			<nav class="flex items-center gap-5 text-sm" aria-label="Primary">
				<a href={resolve('/docs')} class="text-ink-secondary transition-colors hover:text-accent">
					Docs
				</a>
			</nav>
			<ThemeToggle />
		</div>
	</div>
</header>
