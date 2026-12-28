<script lang="ts">
	/**
	 * The steps from a feed to a stored file. Choosing a step shows what it does
	 * and links to the page that explains it. Every step's panel is laid out in
	 * the same place, so the box keeps the height of the longest and nothing
	 * below it moves when the choice changes.
	 */
	import { resolve } from '$app/paths';

	interface Step {
		readonly title: string;
		readonly when: string;
		readonly body: string;
		readonly pageTitle: string;
		readonly href: string;
	}

	const STEPS: readonly Step[] = [
		{
			title: 'Collect',
			when: 'Every 30 seconds',
			body: "Vehicle positions are polled from CTA's feeds. Each response is saved unchanged.",
			pageTitle: 'Data sources',
			href: resolve('/docs/[slug]', { slug: 'data-sources' })
		},
		{
			title: 'Pack',
			when: 'Each night',
			body: "The day's responses are packed into one file per feed. Only valid responses are packed.",
			pageTitle: 'Missing data',
			href: resolve('/docs/[slug]', { slug: 'missing-data' })
		},
		{
			title: 'Find stop times',
			when: 'Each night',
			body: "Positions are turned into one row per trip per stop. Each time records the method used, and is null when it can't be determined.",
			pageTitle: 'Bus stop times',
			href: resolve('/docs/[slug]', { slug: 'buses' })
		},
		{
			title: 'Check',
			when: 'Before storing',
			body: "Each file is checked before it is stored. For example, an arrival can't be later than its departure, and a trip's times can't go backwards. If a check fails, the day's earlier file is kept.",
			pageTitle: 'Bus stop times',
			href: resolve('/docs/[slug]', { slug: 'buses' })
		}
	];

	let selected = $state(0);
</script>

<section aria-labelledby="pipeline-title" class="border-t-2 border-ink-primary pt-2">
	<div class="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
		<h2 id="pipeline-title" class="text-2xl">Processing steps</h2>
		<p class="text-[0.8125rem] text-ink-muted">Select a step for details.</p>
	</div>

	<ol class="mt-7 grid grid-cols-2 gap-3 lg:grid-cols-4">
		{#each STEPS as step, index (step.title)}
			<li class="flex">
				<button
					type="button"
					aria-pressed={selected === index}
					onclick={() => (selected = index)}
					class={[
						'w-full cursor-pointer rounded-lg border px-4.5 pt-4.5 pb-4 text-left transition-colors sm:min-h-32',
						selected === index
							? 'border-ink-primary bg-surface-raised shadow-[0_1px_0_var(--color-ink-primary)]'
							: 'border-line-default hover:border-line-strong'
					]}
				>
					<span class="block text-[2rem] leading-none text-accent">{index + 1}</span>
					<span class="mt-3.5 block font-semibold text-ink-primary">{step.title}</span>
					<span class="mt-1 block text-[0.8125rem] text-ink-muted">{step.when}</span>
				</button>
			</li>
		{/each}
	</ol>

	<div class="mt-4 grid">
		{#each STEPS as step, index (step.title)}
			<div
				class={[
					'flex flex-wrap content-start items-start justify-between gap-x-12 gap-y-4 rounded-lg border border-line-subtle bg-surface-raised px-6 py-6 [grid-area:1/1] sm:px-7',
					selected !== index && 'invisible'
				]}
			>
				<div class="min-w-0 flex-[1_1_30rem]">
					<p class="text-xs font-medium text-ink-muted">
						Step {index + 1} · {step.title}
					</p>
					<p class="mt-2.5 max-w-[40rem] text-[1.0625rem] leading-relaxed text-ink-primary">
						{step.body}
					</p>
				</div>
				<a
					href={step.href}
					class="flex-none text-[0.9375rem] font-medium text-accent hover:text-accent-hover"
				>
					Read {step.pageTitle} <span aria-hidden="true">→</span>
				</a>
			</div>
		{/each}
	</div>
	<p class="mt-3.5 text-[0.8125rem] text-ink-muted">
		Stop times can be recalculated for any date from the packed files. Packing can be rerun for 180
		days, until the raw responses are deleted.
	</p>
</section>
