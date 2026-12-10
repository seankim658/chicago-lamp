<script lang="ts">
	/**
	 * One button that steps through light, dark and system themes, for screens
	 * too narrow for the three-way switch.
	 */
	import { onMount } from 'svelte';
	import {
		getStoredPreference,
		nextPreference,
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
</script>

<button
	type="button"
	aria-label="Theme: {preference}. Change theme"
	onclick={() => setPreference(nextPreference(preference))}
	class="group flex size-11 cursor-pointer items-center justify-center"
>
	<span
		class="flex size-[2.125rem] items-center justify-center rounded-full border border-line-default bg-surface-raised text-ink-primary group-hover:border-line-strong"
	>
		<ThemeIcon {preference} />
	</span>
</button>
