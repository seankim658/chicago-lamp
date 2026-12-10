<script lang="ts">
	/**
	 * List the page's h2 and h3 headings as in-page links, and mark the one
	 * nearest the top of the screen as the reader scrolls.
	 */
	import { untrack } from 'svelte';

	interface TocEntry {
		readonly id: string;
		readonly text: string;
		readonly level: number;
	}

	let {
		contentEl,
		slug
	}: {
		contentEl: HTMLElement | null;
		slug: string;
	} = $props();

	let entries = $state<TocEntry[]>([]);
	let activeId = $state('');

	// Read the headings again whenever the page changes.
	$effect(() => {
		void slug;
		const el = contentEl;
		if (el === null) {
			untrack(() => (entries = []));
			return;
		}

		const found = Array.from(el.querySelectorAll<HTMLElement>('h2, h3'))
			.filter((h) => h.id !== '')
			.map((h) => ({
				id: h.id,
				text: h.textContent ?? '',
				level: Number(h.tagName.slice(1))
			}));

		untrack(() => (entries = found));
	});

	$effect(() => {
		if (entries.length === 0) {
			untrack(() => (activeId = ''));
			return;
		}

		const observer = new IntersectionObserver(
			(observed) => {
				for (const entry of observed) {
					if (entry.isIntersecting) {
						activeId = entry.target.id;
					}
				}
			},
			{ rootMargin: '0px 0px -80% 0px' }
		);

		for (const entry of entries) {
			const el = document.getElementById(entry.id);
			if (el !== null) observer.observe(el);
		}

		return () => observer.disconnect();
	});
</script>

{#if entries.length > 0}
	<nav aria-label="On this page" class="text-sm">
		<h2
			class="mb-3 font-sans! text-[0.6875rem] font-semibold tracking-widest text-ink-muted uppercase"
		>
			On this page
		</h2>
		<ul class="space-y-1.5">
			{#each entries as entry (entry.id)}
				<li class={entry.level === 3 ? 'pl-3' : ''}>
					<a
						href={`#${entry.id}`}
						aria-current={activeId === entry.id ? 'true' : undefined}
						class={`block transition-colors ${
							activeId === entry.id ? 'text-accent' : 'text-ink-muted hover:text-ink-primary'
						}`}
					>
						{entry.text}
					</a>
				</li>
			{/each}
		</ul>
	</nav>
{/if}
