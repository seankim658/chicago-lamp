<script lang="ts">
	import type { Observation } from '../../observations/csv.ts';
	import type { Platform } from '../platform-list.ts';
	import {
		formatTime,
		platformTitle,
		type ClockStatus,
		type RecordingRow
	} from '../recording-view.ts';
	import ClockNotice from './ClockNotice.svelte';
	import LineName from '#lib/ui/LineName.svelte';
	import RecordingList from './RecordingList.svelte';
	import StationBox from './StationBox.svelte';

	let {
		stationName,
		platforms,
		status,
		latest,
		rows,
		onTap,
		onUndo,
		onSetLine,
		onRemove,
		onChangePlatforms,
		onReview,
		onDownload
	}: {
		stationName: string;
		/** The chosen platforms, one tap button each. */
		platforms: readonly Platform[];
		status: ClockStatus;
		/** The train Undo would remove, or null. */
		latest: Observation | null;
		rows: readonly RecordingRow[];
		onTap: (platform: Platform) => void;
		onUndo: () => void;
		onSetLine: (observationId: string, routeId: string | null) => void;
		onRemove: (observationId: string) => void;
		onChangePlatforms: () => void;
		onReview: () => void;
		onDownload: () => void;
	} = $props();

	const blocked = $derived(
		status.kind === 'checking' || status.kind === 'waiting' || status.kind === 'moved-back'
	);
	const single = $derived(platforms.length === 1);
	const latestPlatform = $derived(
		latest === null ? undefined : platforms.find((platform) => platform.stopId === latest.stopId)
	);
	// Room for the latest train is kept from the start, so the buttons don't jump when it appears.
	const latestRoom = $derived(
		platforms.some((platform) => platform.lines.length > 1) ? 'min-h-38' : 'min-h-18'
	);
	const detail = $derived(
		single && platforms[0] ? platformTitle(platforms[0], []) : `${platforms.length} platforms`
	);
</script>

<div class="flex flex-1 flex-col gap-3 lg:grid lg:grid-cols-[minmax(0,1fr)_20rem] lg:gap-10">
	<div class="flex flex-1 flex-col gap-3">
		<StationBox
			name={stationName}
			{detail}
			changeLabel={single ? 'Change platform' : 'Change platforms'}
			onChange={onChangePlatforms}
		/>
		<h1 class="sr-only lg:not-sr-only lg:mt-1 lg:text-3xl">Tap the moment a train stops</h1>
		<ClockNotice {status} />

		<!-- On a phone, equal space above the buttons and below the latest train centres them. -->
		<div class="flex-1 lg:hidden"></div>
		<div class={['flex flex-col gap-3', !single && 'lg:grid lg:grid-cols-2 lg:gap-4']}>
			{#each platforms as platform (platform.stopId)}
				{@const only = platform.lines.length === 1 ? platform.lines[0] : undefined}
				<button
					type="button"
					disabled={blocked}
					onclick={() => onTap(platform)}
					class={[
						'flex flex-col items-center justify-center gap-2 bg-action px-4 text-action-ink hover:bg-action-hover active:bg-action-active disabled:cursor-not-allowed disabled:opacity-50',
						single ? 'h-64 lg:h-72' : platforms.length === 2 ? 'h-47 lg:h-72' : 'h-32 lg:h-56'
					]}
				>
					<span
						class="text-center text-[28px] leading-tight font-semibold text-balance lg:text-2xl"
					>
						{#if !single && only?.line.color}
							<span
								aria-hidden="true"
								class="mr-2.5 inline-block size-4 align-[0.1em] shadow-[0_0_0_2px_var(--color-action-ink)]"
								style:background-color={only.line.color}
							></span>
						{/if}
						{single ? 'Train stopped' : platformTitle(platform, platforms)}
					</span>
					<span class="text-[15px]">
						{single ? 'Tap the moment it comes to a stop' : 'Tap when a train stops on this side'}
					</span>
				</button>
			{/each}
		</div>

		<div class={[latestRoom, 'lg:min-h-0']}>
			{#if latest !== null}
				<section
					aria-label="Latest train"
					aria-live="polite"
					class="flex flex-col gap-2.5 border border-line-default bg-surface-raised px-3.5 py-2.5"
				>
					<div class="flex items-center justify-between gap-3">
						<span class="flex flex-col gap-0.5">
							<span class="font-semibold">{formatTime(latest.observedUtcMs)} recorded</span>
							{#if !single && latestPlatform}
								<span class="text-sm text-ink-secondary">
									{platformTitle(latestPlatform, platforms)}
								</span>
							{/if}
						</span>
						<button
							type="button"
							onclick={onUndo}
							class="min-h-11 px-1 text-[15px] font-medium text-accent hover:text-accent-hover"
						>
							Undo
						</button>
					</div>
					{#if latestPlatform && latestPlatform.lines.length > 1}
						<span class="text-sm text-ink-secondary">Which line was it? Optional.</span>
						<div class="grid grid-cols-3 gap-2">
							{#each latestPlatform.lines as { line } (line.routeId)}
								<button
									type="button"
									aria-pressed={latest.routeId === line.routeId}
									onclick={() => onSetLine(latest.observationId, line.routeId)}
									class="flex h-11 items-center justify-center border border-line-strong bg-surface-raised text-[15px] font-medium aria-pressed:border-ink-primary aria-pressed:bg-ink-primary aria-pressed:text-surface-page"
								>
									<LineName name={line.name} color={line.color} />
								</button>
							{/each}
							<button
								type="button"
								aria-pressed={latest.routeId === null}
								onclick={() => onSetLine(latest.observationId, null)}
								class="h-11 border border-line-strong bg-surface-raised text-[15px] font-medium aria-pressed:border-ink-primary aria-pressed:bg-ink-primary aria-pressed:text-surface-page"
							>
								Not sure
							</button>
						</div>
					{/if}
				</section>
			{/if}
		</div>

		<div class="flex-1 lg:hidden"></div>
		<button
			type="button"
			onclick={onReview}
			disabled={rows.length === 0}
			class="h-13 border border-ink-primary text-base font-semibold disabled:border-line-default disabled:text-ink-secondary lg:hidden"
		>
			{rows.length === 0
				? 'No trains recorded yet'
				: `Review and download (${rows.length} ${rows.length === 1 ? 'train' : 'trains'})`}
		</button>
	</div>

	<section aria-labelledby="recordings-heading" class="hidden flex-col gap-3 lg:flex">
		<h2 id="recordings-heading" class="text-2xl">Your recordings ({rows.length})</h2>
		{#if rows.length === 0}
			<p class="text-ink-secondary">Trains you record show here.</p>
		{:else}
			<RecordingList {rows} {onRemove} />
			<button
				type="button"
				onclick={onDownload}
				class="flex h-12 items-center justify-center gap-2.5 bg-action font-semibold text-action-ink hover:bg-action-hover"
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
		{/if}
	</section>
</div>
