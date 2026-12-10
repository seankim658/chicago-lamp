<script lang="ts">
	/**
	 * The station check's recording page.
	 *
	 * One page holds every screen, so it can work offline as a single cached
	 * page, and a reload goes back to where the saved session left off.
	 */
	import { onMount } from 'svelte';
	import { observationsCsv, type Observation } from '#lib/observations/csv.ts';
	import { browserClockSource, ClockWatch } from '#lib/station-check/clock.ts';
	import { downloadText } from '#lib/station-check/download.ts';
	import {
		loadPlatformList,
		type ListFailure,
		type Platform,
		type PlatformList
	} from '#lib/station-check/platform-list.ts';
	import {
		clockStatus,
		csvFileName,
		defaultRoute,
		recordingRows,
		recordingsSummary
	} from '#lib/station-check/recording-view.ts';
	import {
		agree,
		choosePlatforms,
		chooseStation,
		clearRecordings,
		keepClockCheck,
		NEW_SESSION,
		record,
		recordBlock,
		remove,
		setLine,
		undo,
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
	import RecordScreen from '#lib/station-check/ui/RecordScreen.svelte';
	import ReviewScreen from '#lib/station-check/ui/ReviewScreen.svelte';
	import SendScreen from '#lib/station-check/ui/SendScreen.svelte';
	import StationScreen from '#lib/station-check/ui/StationScreen.svelte';
	import StepList, { type Step } from '#lib/station-check/ui/StepList.svelte';

	type Screen = 'loading' | 'consent' | 'station' | 'platform' | 'record' | 'review' | 'send';

	const TICK_MS = 1000;
	const TAP_BUZZ_MS = 30;

	let session = $state<Session>(NEW_SESSION);
	let platformList = $state<PlatformList | null>(null);
	let listFailure = $state<ListFailure | null>(null);
	let retrying = $state(false);
	let lastTriedAt = $state<Date | null>(null);
	let screen = $state<Screen>('loading');
	let storageWarning = $state<string | null>(null);
	let store: KeyValueStore | null = null;
	let nowMs = $state(Date.now());
	let online = $state(true);
	/** The last download, to say whether the file is current and name it on the send screen. */
	let lastDownload = $state<{ fileName: string; recordings: readonly Observation[] } | null>(null);

	// Each screen opens at its top, as a new page would, so a screen scrolled
	// down to its button doesn't hide the top of the next one. It jumps there,
	// since a glide past the old screen's place would look like a scroll.
	let shownScreen: Screen = 'loading';
	$effect(() => {
		if (screen !== shownScreen) {
			shownScreen = screen;
			window.scrollTo({ top: 0, behavior: 'instant' });
		}
	});

	const step = $derived<Step>(
		screen === 'loading' || screen === 'consent'
			? 'Agree'
			: screen === 'station'
				? 'Station'
				: screen === 'platform'
					? 'Platforms'
					: screen === 'send'
						? 'Send'
						: 'Record'
	);
	const station = $derived(
		platformList?.stations.find((candidate) => candidate.stationId === session.stationId)
	);
	const chosenPlatforms = $derived(
		station?.platforms.filter((platform) => session.stopIds.includes(platform.stopId)) ?? []
	);
	const status = $derived(clockStatus(session.clock, nowMs, online));
	const rows = $derived(
		platformList === null ? [] : recordingRows(session.recordings, platformList, session.stationId)
	);
	const latest = $derived(
		session.recordings.find((recording) => recording.observationId === session.undoableId) ?? null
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
		const tick = () => {
			nowMs = Date.now();
			online = navigator.onLine;
		};
		clock.start();
		tick();
		const ticker = setInterval(tick, TICK_MS);
		window.addEventListener('online', measure);
		return () => {
			clock.stop();
			clearInterval(ticker);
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
		if (station === undefined) {
			return 'station';
		}
		return chosenPlatforms.length === 0 ? 'platform' : 'record';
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
		screen = firstScreen();
	}

	function pickStation(stationId: string): void {
		update(chooseStation(session, stationId));
		screen = 'platform';
	}

	function pickPlatforms(stopIds: string[]): void {
		update(choosePlatforms(session, stopIds));
		screen = 'record';
	}

	function tap(platform: Platform): void {
		const localMs = Date.now();
		if (recordBlock(session, localMs) !== null) {
			return;
		}
		const routeId = defaultRoute(platform);
		update(record(session, { stopId: platform.stopId, routeId, localMs }, crypto.randomUUID()));
		navigator.vibrate?.(TAP_BUZZ_MS);
	}

	/** Save the recordings as a file, then show how to send it. */
	function download(): void {
		const fileName = csvFileName(Date.now());
		downloadText(fileName, observationsCsv(session.recordings));
		lastDownload = { fileName, recordings: session.recordings };
		screen = 'send';
	}

	function clearAfterSending(): void {
		update(clearRecordings(session));
		lastDownload = null;
		screen = 'record';
	}
</script>

<svelte:head>
	<title>Station check · Chicago LAMP</title>
	<meta name="description" content="Record when trains stop at your 'L' platform." />
</svelte:head>

<div
	class="mx-auto max-w-md px-6 pt-8 pb-6 lg:grid lg:max-w-[82.5rem] lg:grid-cols-[13.75rem_minmax(0,1fr)] lg:gap-14 lg:px-12 lg:pt-12 lg:pb-16"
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

	<!-- On a phone the screen fills the height below the header and its line, so its main button sits at the bottom. -->
	<div
		class="flex min-h-[calc(100dvh-var(--site-header-height)-1px-3.5rem)] flex-col gap-4 lg:min-h-0"
	>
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
		{:else if screen === 'record' && chosenPlatforms.length > 0}
			<RecordScreen
				stationName={station.name}
				platforms={chosenPlatforms}
				{status}
				{latest}
				{rows}
				onTap={tap}
				onUndo={() => update(undo(session))}
				onSetLine={(id, routeId) => update(setLine(session, id, routeId))}
				onRemove={(id) => update(remove(session, id))}
				onChangePlatforms={() => (screen = 'platform')}
				onReview={() => (screen = 'review')}
				onDownload={download}
			/>
		{:else if screen === 'review'}
			<ReviewScreen
				summary={recordingsSummary(session.recordings, station.name)}
				{rows}
				fileName={csvFileName(nowMs)}
				downloaded={lastDownload?.recordings === session.recordings}
				onBack={() => (screen = 'record')}
				onRemove={(id) => update(remove(session, id))}
				onDownload={download}
			/>
		{:else if screen === 'send' && lastDownload !== null}
			<SendScreen
				fileName={lastDownload.fileName}
				trainCount={session.recordings.length}
				onBack={() => (screen = 'review')}
				onClear={clearAfterSending}
			/>
		{:else}
			{#key station.stationId}
				<PlatformScreen
					{station}
					chosenStopIds={session.stopIds}
					onChoose={pickPlatforms}
					onChangeStation={() => (screen = 'station')}
				/>
			{/key}
		{/if}
	</div>
</div>
