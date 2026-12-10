/**
 * Keep the reader's choice of light, dark or system theme, and apply it.
 *
 * A choice of light or dark is stored in the browser, and system follows the
 * operating system's setting. The inline script in app.html applies the stored
 * choice before the first paint, and this module applies later changes.
 */

import { browser } from '$app/env';

export type ThemePreference = 'light' | 'dark' | 'system';
export type ResolvedTheme = 'light' | 'dark';

const STORAGE_KEY = 'theme';
const ORDER: readonly ThemePreference[] = ['light', 'dark', 'system'];

const listeners = new Set<(preference: ThemePreference) => void>();

export function getStoredPreference(): ThemePreference {
	if (!browser) return 'system';
	try {
		const stored = localStorage.getItem(STORAGE_KEY);
		return stored === 'light' || stored === 'dark' ? stored : 'system';
	} catch {
		return 'system';
	}
}

export function resolvePreference(preference: ThemePreference): ResolvedTheme {
	if (preference !== 'system') return preference;
	if (!browser) return 'light';
	return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

export function setPreference(preference: ThemePreference): void {
	if (!browser) return;
	try {
		if (preference === 'system') {
			localStorage.removeItem(STORAGE_KEY);
		} else {
			localStorage.setItem(STORAGE_KEY, preference);
		}
	} catch {
		// Storage can be blocked. The theme still changes for this visit.
	}
	applyTheme(resolvePreference(preference));
	listeners.forEach((listener) => listener(preference));
}

/** Return the choice after `preference`, in the order light, dark, system. */
export function nextPreference(preference: ThemePreference): ThemePreference {
	return ORDER[(ORDER.indexOf(preference) + 1) % ORDER.length] ?? 'system';
}

/**
 * Call `listener` with each new choice, so every theme control on the page
 * shows it. Return a function that stops the calls.
 */
export function onPreferenceChange(listener: (preference: ThemePreference) => void): () => void {
	listeners.add(listener);
	return () => listeners.delete(listener);
}

function applyTheme(resolved: ResolvedTheme): void {
	if (resolved === 'dark') {
		document.documentElement.setAttribute('data-theme', 'dark');
	} else {
		document.documentElement.removeAttribute('data-theme');
	}
}
