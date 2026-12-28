<script lang="ts">
	/**
	 * Trains drawn with time across and stations down, one line for each.
	 *
	 * A reader picks a station to see when trains reached it and its longest
	 * wait. The drawing stretches to its box, so everything with a shape to
	 * keep, such as text and dots, is laid over it by percentage. A phone shows
	 * part of the chart at a time and scrolls sideways.
	 */
	import { onMount } from 'svelte';
	import {
		bunchAfterWait,
		chartSeconds,
		chartTitle,
		clockSpan,
		firstPick,
		hourLabel,
		knownArrivals,
		pickableStations,
		trainBeforeWait,
		trainPath,
		trainsAt,
		waitMinutes,
		wholeMinutes,
		type TrainChart
	} from './train-chart.ts';

	let { chart }: { chart: TrainChart } = $props();

	/** How near an edge a wait's label can be centred without running off, as a percentage. */
	const LABEL_MARGIN = 13;
	/** How much of the chart shows before the train it first scrolls to, in seconds. */
	const SCROLL_LEAD = 150;

	let picked = $derived(firstPick(chart));
	let scroller: HTMLDivElement;

	const width = $derived(chartSeconds(chart));
	const height = $derived(chart.stations[chart.stations.length - 1].seconds);
	const pickable = $derived(pickableStations(chart));
	const everyTrain = $derived(chart.trains.map((train) => trainPath(chart, train)).join(''));
	const hours = $derived(
		Array.from({ length: chart.endHour - chart.startHour + 1 }, (_, index) => index)
	);

	const oneTrain = $derived(trainBeforeWait(chart));
	const oneTrainTimes = $derived(knownArrivals(oneTrain));
	const oneTrainStart = $derived(oneTrainTimes[0]);
	const oneTrainEnd = $derived(oneTrainTimes[oneTrainTimes.length - 1]);

	const bunch = $derived(bunchAfterWait(chart));
	const bunchEnd = $derived(bunch.arrivals[bunch.arrivals.length - 1]);
	const bunchMinutes = $derived(wholeMinutes(bunchEnd - bunch.arrivals[0]));

	const station = $derived(chart.stations[picked]);
	const shown = $derived(trainsAt(chart, picked));
	const waitMiddle = $derived((shown.longest.from + shown.longest.to) / 2);

	// A phone's view then holds both the picked out train's label and the wait after it.
	onMount(() => {
		const left = pixels(oneTrainStart - SCROLL_LEAD);
		scroller.scrollTo({ left, behavior: 'instant' });
	});

	function pick(index: number): void {
		picked = index;
		scroller.scrollTo({ left: pixels(waitMiddle) - scroller.clientWidth / 2 });
	}

	function pixels(seconds: number): number {
		return (seconds / width) * scroller.scrollWidth;
	}

	function across(seconds: number): string {
		return `${(seconds / width) * 100}%`;
	}

	function down(seconds: number): string {
		return `${(seconds / height) * 100}%`;
	}

	function labelAcross(seconds: number): string {
		const percent = (seconds / width) * 100;
		return `${Math.min(100 - LABEL_MARGIN, Math.max(LABEL_MARGIN, percent))}%`;
	}
</script>

<div class="mt-6 flex text-sm">
	<div
		role="group"
		aria-labelledby="pick-station"
		class="relative mt-12 h-[32.5rem] w-28 flex-none sm:w-36"
	>
		<span id="pick-station" class="absolute -top-12 left-0 leading-6 font-semibold">
			Pick a station
		</span>
		{#each pickable as index (index)}
			<button
				type="button"
				aria-pressed={index === picked}
				onclick={() => pick(index)}
				class="group absolute left-0 h-10 w-full -translate-y-1/2 cursor-pointer text-left"
				style:top={down(chart.stations[index].seconds)}
			>
				<span
					class={[
						'-ml-1.5 px-1.5 py-0.5 whitespace-nowrap underline-offset-4',
						index === picked
							? 'bg-action font-semibold text-action-ink'
							: 'underline decoration-line-strong group-hover:decoration-ink-primary'
					]}
				>
					{chart.stations[index].name}
				</span>
			</button>
		{/each}
	</div>

	<div
		bind:this={scroller}
		class="-mr-6 min-w-0 flex-1 overflow-x-auto overflow-y-hidden motion-safe:scroll-smooth sm:mr-0"
	>
		<div class="min-w-[51rem]">
			<div class="relative h-12 leading-6">
				<span
					class="absolute top-1 bottom-0 border-l-2 border-ink-primary pl-2 font-semibold whitespace-nowrap"
					style:left={across(oneTrainStart)}
				>
					One train, {clockSpan(chart, oneTrainStart, oneTrainEnd)}
				</span>
			</div>

			<div class="relative h-[32.5rem]">
				<svg
					role="img"
					aria-label="{chartTitle(chart)}, drawn as one line for each train"
					viewBox="0 0 {width} {height}"
					preserveAspectRatio="none"
					class="block size-full"
				>
					{#each hours as hour (hour)}
						<path d="M{hour * 3600} 0V{height}" class="stroke-line-default" />
					{/each}
					{#each pickable as index (index)}
						<path d="M0 {chart.stations[index].seconds}H{width}" class="stroke-line-subtle" />
					{/each}
					<path d={everyTrain} stroke={chart.line.color} stroke-width="2.25" />
					<path d={trainPath(chart, oneTrain)} class="stroke-ink-primary" stroke-width="4" />
					<path d="M0 {station.seconds}H{width}" class="stroke-ink-primary" stroke-width="1.5" />
					<path
						d="M{shown.longest.from} {station.seconds}H{shown.longest.to}"
						class="stroke-ink-primary"
						stroke-width="7"
					/>
				</svg>

				{#each shown.arrivals as arrival, index (index)}
					<span
						aria-hidden="true"
						class="absolute size-2 -translate-1/2 rounded-full bg-ink-primary"
						style:left={across(arrival)}
						style:top={down(station.seconds)}
					></span>
				{/each}
				<span
					class="absolute bg-surface-page px-2 py-0.5 font-semibold whitespace-nowrap ring-[1.5px]"
					style:left={across(bunchEnd)}
					style:top={down(chart.stations[bunch.station].seconds)}
					style:transform="translate(0.75rem, {picked === bunch.station
						? '0.75rem'
						: 'calc(-50% - 0.5rem)'})"
					style:--tw-ring-color={chart.line.color}
				>
					Then {bunch.arrivals.length} trains in {bunchMinutes} minutes
				</span>
				<span
					class="absolute bg-ink-primary px-2 py-0.5 font-semibold whitespace-nowrap text-ink-inverse"
					style:left={labelAcross(waitMiddle)}
					style:top={down(station.seconds)}
					style:transform="translate(-50%, {picked === 0 ? '0.75rem' : 'calc(-100% - 0.75rem)'})"
				>
					{waitMinutes(shown.longest)} minutes with no train
				</span>
			</div>

			<div class="relative h-8 text-ink-secondary">
				{#each hours as hour (hour)}
					<span
						class={[
							'absolute top-2 whitespace-nowrap',
							hour === hours.length - 1 ? '-translate-x-full' : hour > 0 && '-translate-x-1/2'
						]}
						style:left={across(hour * 3600)}
					>
						{hourLabel(chart.startHour + hour)}
					</span>
				{/each}
			</div>
		</div>
	</div>
</div>

<p aria-live="polite" class="mt-5 text-lg leading-snug sm:text-xl">
	<strong class="font-semibold">
		At {station.name}, trains came between {waitMinutes(shown.shortest)} and {waitMinutes(
			shown.longest
		)} minutes apart.
	</strong>
	Each dot is a train reaching {station.name}.
</p>

<style>
	/* The drawing is stretched, so its strokes must not be. */
	path {
		fill: none;
		stroke-linejoin: round;
		vector-effect: non-scaling-stroke;
	}
</style>
