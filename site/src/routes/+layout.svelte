<script lang="ts">
	import type { Snippet } from 'svelte';
	import '../app.css';
	import '@fontsource/big-shoulders-display/800.css';
	import '@fontsource/libre-franklin/400.css';
	import '@fontsource/libre-franklin/500.css';
	import '@fontsource/libre-franklin/600.css';
	import { page } from '$app/state';
	import favicon from '#lib/assets/favicon.svg';
	import SiteHeader from '#lib/ui/SiteHeader.svelte';
	import SiteFooter from '#lib/ui/SiteFooter.svelte';

	let { children }: { children: Snippet } = $props();

	const isHome = $derived(page.route.id === '/');
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
</svelte:head>

<div class="flex min-h-dvh flex-col">
	<SiteHeader ruled={!isHome} />

	<main class="flex-1">
		{@render children()}
	</main>

	<SiteFooter />
</div>
