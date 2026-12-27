<script lang="ts">
	/** A DuckDB query to copy, which reads a published file in place. */
	import { duckdbQuery } from '../format.ts';
	import { fileUrl, MANIFEST_URL } from '../load.ts';

	/** The published path of the bus events file the query reads. */
	let { path }: { path: string } = $props();

	const COPIED_FOR_MS = 2000;

	const query = $derived(duckdbQuery(fileUrl(path)));
	let copyLabel = $state('Copy');

	async function copy(): Promise<void> {
		try {
			await navigator.clipboard.writeText(query);
			copyLabel = 'Copied';
		} catch (error) {
			console.warn('The query could not be copied.', error);
			copyLabel = 'Select it to copy';
		}
		setTimeout(() => (copyLabel = 'Copy'), COPIED_FOR_MS);
	}
</script>

<div class="rounded-[10px] bg-surface-code px-6 py-5 text-[#f1f1ef]">
	<div class="mb-3.5 flex items-center justify-between gap-4">
		<h2 class="font-sans text-sm font-semibold">Query a file in place with DuckDB</h2>
		<button
			type="button"
			onclick={copy}
			class="min-h-9 cursor-pointer rounded-md border border-[#8a8a87] px-3.5 text-[0.8125rem] hover:border-[#c4c4c0]"
		>
			<span aria-live="polite">{copyLabel}</span>
		</button>
	</div>
	<pre class="overflow-x-auto font-mono text-[0.8125rem] leading-relaxed">{query}</pre>
	<p class="mt-3.5 text-[0.8125rem] text-[#c4c4c0]">
		No sign-in or key. Every file is also listed with its row count and coverage in
		<a href={MANIFEST_URL} rel="external" class="underline hover:no-underline">index.json</a>.
	</p>
</div>
