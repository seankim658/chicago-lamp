// mdsvex compiles each Markdown file to a Svelte component.
declare module '*.md' {
	import type { Component } from 'svelte';

	const component: Component;
	export default component;
}
