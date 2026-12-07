<script lang="ts">
	import type { Snippet } from 'svelte';
	import { resolve } from '$app/paths';
	import '#lib/site.css';

	let { children }: { children: Snippet } = $props();

	const REPO_URL = 'https://github.com/seankim658/chicago-lamp';
</script>

<header>
	<nav>
		<a href={resolve('/')} class="name">Chicago LAMP</a>
		<a href={resolve('/guide')}>Guide</a>
		<a href={resolve('/data-dictionary')}>Data dictionary</a>
	</nav>
</header>

<main>
	{@render children()}
</main>

<footer>
	<p>
		The data is provided by the Chicago Transit Authority. It is subject to CTA's Developer License
		Agreement and is not endorsed by CTA.
	</p>
	<p><a href={REPO_URL}>Source code on GitHub</a></p>
</footer>
