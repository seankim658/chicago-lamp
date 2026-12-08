<script lang="ts">
	/**
	 * The station check's recording page.
	 *
	 * One page holds every screen, so it can work offline as a single cached
	 * page, and a reload goes back to where the saved session left off.
	 */
	import { onMount } from 'svelte';
	import { browserClockSource, ClockWatch } from '#lib/station-check/clock.ts';
	import {
		loadPlatformList,
		type ListFailure,
		type PlatformList
	} from '#lib/station-check/platform-list.ts';
	import {
		agree,
		choosePlatforms,
		chooseStation,
		keepClockCheck,
		NEW_SESSION,
		type Session
	} from '#lib/station-check/session.ts';
	import {
		browserStore,
		loadSession,
		saveSession,
		type KeyValueStore
	} from '#lib/station-check/session-storage.ts';
	import ConsentScreen, { CONSENT_VERSION } from '#lib/station-check/ui/ConsentScreen.svelte';
	import ListUnavailable from '#lib/station-check/ui/ListUnavailable.svelte';
	import PlatformScreen from '#lib/station-check/ui/PlatformScreen.svelte';
	import StationScreen from '#lib/station-check/ui/StationScreen.svelte';
	import StepList, { type Step } from '#lib/station-check/ui/StepList.svelte';

	type Screen = 'loading' | 'consent' | 'station' | 'platform';

	let session = $state<Session>(NEW_SESSION);
	let platformList = $state<PlatformList | null>(null);
	let listFailure = $state<ListFailure | null>(null);
	let retrying = $state(false);
	let lastTriedAt = $state<Date | null>(null);
	let screen = $state<Screen>('loading');
	let storageWarning = $state<string | null>(null);
	let store: KeyValueStore | null = null;

	const step = $derived<Step>(
		screen === 'loading' || screen === 'consent'
			? 'Agree'
			: screen === 'station'
				? 'Station'
				: 'Platforms'
	);
	const station = $derived(
		platformList?.stations.find((candidate) => candidate.stationId === session.stationId)
	);

	onMount(() => {
		store = browserStore();
		const loaded = loadSession(store);
		session = loaded.session;
		storageWarning = loadWarning(loaded.droppedRecordings, loaded.unreadable);
		void loadPlatforms();
		const clock = new ClockWatch(browserClockSource(), (check) => {
			update(keepClockCheck(session, check));
		});
		const measure = () => void clock.measure();
		clock.start();
		window.addEventListener('online', measure);
		return () => {
			clock.stop();
			window.removeEventListener('online', measure);
		};
	});

	async function loadPlatforms(): Promise<void> {
		const loaded = await loadPlatformList(fetch);
		platformList = loaded.list;
		listFailure = loaded.failure;
		screen = firstScreen();
	}

	async function retryPlatforms(): Promise<void> {
		retrying = true;
		await loadPlatforms();
		retrying = false;
		lastTriedAt = listFailure === null ? null : new Date();
	}

	/** Go back to where the saved session left off. */
	function firstScreen(): Screen {
		if (session.consentVersion !== CONSENT_VERSION) {
			return 'consent';
		}
		return station === undefined ? 'station' : 'platform';
	}

	function loadWarning(dropped: number, unreadable: boolean): string | null {
		if (unreadable) {
			return 'Recordings saved on this phone could not be read, so they were left out.';
		}
		if (dropped > 0) {
			return `${dropped} saved ${dropped === 1 ? 'recording was' : 'recordings were'} damaged and left out.`;
		}
		return null;
	}

	function update(next: Session): void {
		session = next;
		if (store === null || !saveSession(store, next)) {
			storageWarning =
				"This browser won't save your recordings. Keep this page open until you've downloaded them.";
		}
	}

	function startAfterConsent(): void {
		update(agree(session, CONSENT_VERSION));
		screen = station === undefined ? 'station' : 'platform';
	}

	function pickStation(stationId: string): void {
		update(chooseStation(session, stationId));
		screen = 'platform';
	}

	function pickPlatforms(stopIds: string[]): void {
		update(choosePlatforms(session, stopIds));
	}
</script>

<svelte:head>
	<title>Station check · Chicago LAMP</title>
	<meta name="description" content="Record when trains stop at your 'L' platform." />
</svelte:head>

<div
	class="mx-auto max-w-md px-5 pt-8 pb-6 lg:grid lg:max-w-6xl lg:grid-cols-[13.75rem_minmax(0,1fr)] lg:gap-14 lg:px-8 lg:pt-12 lg:pb-16"
>
	<aside class="hidden flex-col gap-6 lg:flex">
		<span class="text-xs font-medium tracking-wider text-ink-secondary uppercase">
			Station check
		</span>
		<StepList current={step} />
		<p class="text-sm text-ink-secondary">
			Your recordings stay in this browser until you download them.
		</p>
	</aside>

	<!-- On a phone the screen fills the height, so its main button sits at the bottom. -->
	<div class="flex min-h-[calc(100dvh-2.75rem-3.5rem)] flex-col gap-4 lg:min-h-0">
		{#if storageWarning}
			<p role="alert" class="border border-feedback-warning bg-surface-sunken p-3 text-sm">
				{storageWarning}
			</p>
		{/if}

		{#if screen === 'loading'}
			<p class="text-ink-secondary">Loading stations…</p>
		{:else if screen === 'consent'}
			<ConsentScreen onAgree={startAfterConsent} />
		{:else if listFailure !== null || platformList === null}
			<ListUnavailable
				failure={listFailure ?? 'invalid'}
				savedRecordings={session.recordings.length}
				{retrying}
				{lastTriedAt}
				onRetry={retryPlatforms}
			/>
		{:else if screen === 'station' || station === undefined}
			<StationScreen
				stations={platformList.stations}
				lastStationId={session.stationId}
				onChoose={pickStation}
			/>
		{:else}
			<PlatformScreen
				{station}
				chosenStopIds={session.stopIds}
				onChoose={pickPlatforms}
				onChangeStation={() => (screen = 'station')}
			/>
		{/if}
	</div>
</div>
