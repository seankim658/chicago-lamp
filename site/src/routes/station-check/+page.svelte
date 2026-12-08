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

	type Screen = 'loading' | 'consent' | 'station' | 'platform';

	let session = $state<Session>(NEW_SESSION);
	let platformList = $state<PlatformList | null>(null);
	let listFailure = $state<ListFailure | null>(null);
	let retrying = $state(false);
	let lastTriedAt = $state<Date | null>(null);
	let screen = $state<Screen>('loading');
	let storageWarning = $state<string | null>(null);
	let store: KeyValueStore | null = null;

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

	function pickPlatform(stopId: string): void {
		update(choosePlatforms(session, [stopId]));
	}
</script>

<svelte:head>
	<title>Station check · Chicago LAMP</title>
	<meta name="description" content="Record when trains stop at your 'L' platform." />
</svelte:head>

<div class="mx-auto flex min-h-[calc(100dvh-2.75rem)] max-w-md flex-col gap-4 px-5 pt-8 pb-6">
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
			chosenStopId={session.stopIds[0] ?? null}
			onChoose={pickPlatform}
			onChangeStation={() => (screen = 'station')}
		/>
	{/if}
</div>
