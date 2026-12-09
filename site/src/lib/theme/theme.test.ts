import { describe, expect, it } from 'vitest';
import { nextPreference } from './theme.ts';

describe('nextPreference', () => {
	it('steps through light, dark and system, then back to light', () => {
		expect(nextPreference('light')).toBe('dark');
		expect(nextPreference('dark')).toBe('system');
		expect(nextPreference('system')).toBe('light');
	});
});
