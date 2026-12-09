<script lang="ts">
	import { onMount } from 'svelte';
	import {
		getStoredPreference,
		onPreferenceChange,
		setPreference,
		type ThemePreference
	} from '#lib/theme/theme.ts';
	import ThemeIcon from './ThemeIcon.svelte';

	let preference = $state<ThemePreference>('system');

	onMount(() => {
		preference = getStoredPreference();
		return onPreferenceChange((next) => (preference = next));
	});

	type Option = {
		value: ThemePreference;
		label: string;
	};

	const options: Option[] = [
		{ value: 'light', label: 'Light theme' },
		{ value: 'dark', label: 'Dark theme' },
		{ value: 'system', label: 'System theme' }
	];
</script>

<div
	role="group"
	aria-label="Theme preference"
	class="inline-flex rounded-full border border-line-default bg-surface-raised p-0.5"
>
	{#each options as opt (opt.value)}
		<button
			type="button"
			aria-label={opt.label}
			aria-pressed={preference === opt.value}
			onclick={() => setPreference(opt.value)}
			class="flex h-7 w-7 cursor-pointer items-center justify-center rounded-full text-ink-muted transition-colors hover:text-ink-primary aria-pressed:bg-surface-sunken aria-pressed:text-ink-primary"
		>
			<ThemeIcon preference={opt.value} />
		</button>
	{/each}
</div>
