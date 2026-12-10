<script lang="ts">
	/**
	 * The row of numbered steps under a step-by-step page's title, each a link
	 * to its heading. A phone scrolls the row sideways.
	 */
	import { page } from '$app/state';
	import type { Step } from './steps.ts';

	const steps = $derived<readonly Step[]>(page.data.steps ?? []);
</script>

{#if steps.length > 0}
	<nav
		aria-label="Steps"
		class="not-prose -mx-6 mt-8 overflow-x-auto px-6 sm:mx-0 sm:px-0 md:overflow-visible"
	>
		<ol
			class="flex w-max gap-2 pb-1 md:grid md:w-auto md:auto-cols-fr md:grid-flow-col md:gap-0 md:border-t-2 md:border-ink-primary md:pb-0"
		>
			{#each steps as step (step.id)}
				<li class="md:pt-2.5 md:pr-2">
					<a
						href="#{step.id}"
						class="group flex min-h-11 items-center gap-2 rounded-full border border-line-default px-3.5 whitespace-nowrap text-ink-secondary hover:border-line-strong md:block md:min-h-0 md:rounded-none md:border-0 md:px-0 md:whitespace-normal"
					>
						<span class="font-serif text-base font-semibold text-accent md:block md:text-xl">
							{step.number}
						</span>
						<span
							class="text-[0.8125rem] font-medium group-hover:text-ink-primary md:mt-1.5 md:block md:text-xs md:leading-snug md:font-normal"
						>
							{step.title}
						</span>
					</a>
				</li>
			{/each}
		</ol>
	</nav>
{/if}
