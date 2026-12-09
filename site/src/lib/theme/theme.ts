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
}

function applyTheme(resolved: ResolvedTheme): void {
	if (resolved === 'dark') {
		document.documentElement.setAttribute('data-theme', 'dark');
	} else {
		document.documentElement.removeAttribute('data-theme');
	}
}
