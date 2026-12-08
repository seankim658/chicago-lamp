<script lang="ts">
	/**
	 * The station check's recording page.
	 *
	 * One page holds every screen, so it can work offline as a single cached
	 * page, and a reload goes back to where the saved session left off.
	 */
	import { onMount } from 'svelte';
	import { browserClockSource, ClockWatch } from '#lib/station-check/clock.ts';
	import { parsePlatformList, type PlatformList } from '#lib/station-check/platform-list.ts';
	import {
		agree,
		choosePlatform,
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
	import PlatformScreen from '#lib/station-check/ui/PlatformScreen.svelte';
	import StationScreen from '#lib/station-check/ui/StationScreen.svelte';

	type Screen = 'loading' | 'consent' | 'station' | 'platform';

	// The build may not write the file, so it can't be named as a typed static asset.
	const PLATFORMS_URL = '/platforms.json';

	let session = $state<Session>(NEW_SESSION);
	let platformList = $state<PlatformList | null>(null);
	let listFailed = $state(false);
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
		try {
			const response = await fetch(PLATFORMS_URL);
			platformList = response.ok ? parsePlatformList(await response.json()) : null;
		} catch (error) {
			console.warn('The station list could not be loaded.', error);
		}
		listFailed = platformList === null;
		screen = firstScreen();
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
		update(choosePlatform(session, stopId));
	}
</script>

<svelte:head>
	<title>Station check · Chicago LAMP</title>
	<meta name="description" content="Record when trains stop at your 'L' platform." />
</svelte:head>

<div class="mx-auto flex min-h-[calc(100dvh-2.75rem)] max-w-md flex-col gap-4 px-5 pt-4 pb-6">
	{#if storageWarning}
		<p role="alert" class="border border-feedback-warning bg-surface-sunken p-3 text-sm">
			{storageWarning}
		</p>
	{/if}

	{#if screen === 'loading'}
		<p class="text-ink-secondary">Loading stations…</p>
	{:else if screen === 'consent'}
		<ConsentScreen onAgree={startAfterConsent} />
	{:else if listFailed || platformList === null}
		<p class="text-ink-secondary">The station list isn't available right now. Try again later.</p>
	{:else if screen === 'station' || station === undefined}
		<StationScreen
			stations={platformList.stations}
			lastStationId={session.stationId}
			onChoose={pickStation}
		/>
	{:else}
		<PlatformScreen
			{station}
			chosenStopId={session.stopId}
			onChoose={pickPlatform}
			onChangeStation={() => (screen = 'station')}
		/>
	{/if}
</div>
