<script lang="ts">
	/** A published file's download link with its size and row count, or a note that there is none. */
	import { formatBytes, formatRows } from '../format.ts';
	import { fileUrl } from '../load.ts';
	import type { PublishedFile } from '../manifest.ts';

	let {
		file,
		label,
		detailed = true
	}: {
		file: PublishedFile | null;
		/** What the file is, such as "Bus events for Fri 18 Dec", for screen readers. */
		label: string;
		/** Whether to show the size and row count under the link. */
		detailed?: boolean;
	} = $props();
</script>

{#if file === null}
	<span class="text-ink-muted">Not published</span>
{:else}
	<a
		href={fileUrl(file.path)}
		rel="external"
		aria-label="{label}, Parquet, {formatBytes(file.sizeBytes)}"
		class="text-accent underline-offset-2 hover:text-accent-hover hover:underline"
	>
		Parquet
	</a>
	{#if detailed}
		<div class="mt-0.5 text-xs whitespace-nowrap text-ink-muted">
			{formatBytes(file.sizeBytes)} · {formatRows(file.rows)}
		</div>
	{/if}
{/if}
