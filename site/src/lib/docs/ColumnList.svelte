<script lang="ts">
	/**
	 * The data dictionary's columns as rows, for screens too narrow for its
	 * table, with a switch to show only the columns that hold values for buses
	 * or for trains. It sits right after the table it is read from, and the
	 * docs' styles show one or the other.
	 */
	import { page } from '$app/state';
	import { holdsValuesFor, type ColumnGroup, type Mode } from './dictionary.ts';

	const FILTERS: readonly { mode: Mode; label: string }[] = [
		{ mode: 'Both', label: 'All' },
		{ mode: 'Bus', label: 'Bus' },
		{ mode: 'Rail', label: 'Rail' }
	];

	let shown = $state<Mode>('Both');

	const allGroups = $derived<readonly ColumnGroup[]>(page.data.columnGroups ?? []);
	const groups = $derived(
		allGroups
			.map((group) => ({
				name: group.name,
				columns: group.columns.filter((column) => holdsValuesFor(column, shown))
			}))
			.filter((group) => group.columns.length > 0)
	);
	const count = $derived(groups.reduce((sum, group) => sum + group.columns.length, 0));
	const countText = $derived(
		shown === 'Both'
			? `${count} columns`
			: `${count} columns hold ${shown === 'Bus' ? 'bus' : 'rail'} values`
	);
</script>

{#if allGroups.length > 0}
	<div class="column-list not-prose mt-5 md:hidden">
		<div
			role="group"
			aria-label="Show columns for"
			class="grid grid-cols-3 gap-0.5 rounded-full bg-surface-sunken p-0.75"
		>
			{#each FILTERS as filter (filter.mode)}
				<button
					type="button"
					aria-pressed={shown === filter.mode}
					onclick={() => (shown = filter.mode)}
					class={[
						'min-h-10 cursor-pointer rounded-full text-[0.8125rem]',
						shown === filter.mode
							? 'bg-surface-raised font-medium text-ink-primary shadow-sm'
							: 'text-ink-secondary hover:text-ink-primary'
					]}
				>
					{filter.label}
				</button>
			{/each}
		</div>
		<p aria-live="polite" class="mt-3 text-[0.8125rem] text-ink-muted">{countText}</p>

		{#each groups as group (group.name)}
			<section class="mt-7">
				<h3
					class="border-t-2 border-ink-primary pt-2.5 font-sans! text-[0.6875rem] font-semibold tracking-widest uppercase"
				>
					{group.name}
				</h3>
				<dl>
					{#each group.columns as column (column.name)}
						<div class="border-b border-line-subtle py-4">
							<dt class="flex flex-wrap items-center gap-x-2 gap-y-1.5">
								<code class="mr-auto font-mono text-[0.9375rem] font-semibold text-ink-primary">
									{column.name}
								</code>
								<span class="font-mono text-xs text-ink-muted">{column.type}</span>
								{#if column.mode !== 'Both'}
									<span
										class={[
											'rounded-full border px-2 py-0.75 text-[0.6875rem] font-semibold tracking-wider uppercase',
											column.mode === 'Rail'
												? 'border-ink-primary bg-ink-primary text-ink-inverse'
												: 'border-line-default text-ink-secondary'
										]}
									>
										{column.mode} only
									</span>
								{/if}
							</dt>
							<dd class="mt-2 text-[0.9375rem] leading-relaxed text-ink-secondary">
								{#each column.meaning as segment, index (index)}
									{#if segment.code}
										<code
											class="rounded border border-line-subtle bg-surface-sunken px-1 font-mono text-[0.8125rem]"
										>
											{segment.text}
										</code>
									{:else}
										{segment.text}
									{/if}
								{/each}
							</dd>
						</div>
					{/each}
				</dl>
			</section>
		{/each}
	</div>
{/if}
