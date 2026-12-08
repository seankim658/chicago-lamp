<script lang="ts">
	import type { RecordingRow } from '../recording-view.ts';
	import RecordingList from './RecordingList.svelte';

	let {
		summary,
		rows,
		fileName,
		downloaded,
		onBack,
		onRemove,
		onDownload
	}: {
		summary: string;
		rows: readonly RecordingRow[];
		fileName: string;
		/** True once this session's recordings have been downloaded as they now stand. */
		downloaded: boolean;
		onBack: () => void;
		onRemove: (observationId: string) => void;
		onDownload: () => void;
	} = $props();
</script>

<div class="flex flex-1 flex-col gap-3 lg:max-w-xl">
	<button
		type="button"
		onclick={onBack}
		class="flex min-h-11 items-center self-start font-medium text-accent hover:text-accent-hover"
	>
		Back to recording
	</button>
	<h1 class="text-3xl leading-tight lg:text-4xl">Your recordings</h1>
	<p class="text-ink-secondary">{summary}</p>

	<RecordingList {rows} {onRemove} />

	<div class="flex-1"></div>
	<button
		type="button"
		onclick={onDownload}
		disabled={rows.length === 0}
		class="flex h-14 items-center justify-center gap-2.5 bg-accent text-[17px] font-semibold text-accent-ink hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-50"
	>
		<svg
			aria-hidden="true"
			viewBox="0 0 18 18"
			class="size-4.5 fill-none stroke-current stroke-[1.8]"
		>
			<path d="M9 2.5v9M5 8l4 4 4-4M3 15.5h12" />
		</svg>
		Download file
	</button>
	<p aria-live="polite" class="text-center text-sm text-ink-secondary">
		{downloaded ? `Saved ${fileName}.` : `Saves ${fileName}`}
	</p>
</div>
