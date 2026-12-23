<script lang="ts">
	/**
	 * One square shaded by a coverage level, as wide as its container's --cell.
	 * The shades darken with each step down, so they read in grey too.
	 */
	import type { CoverageLevel } from '../archive.ts';

	let { level, title }: { level: CoverageLevel; title?: string | undefined } = $props();
</script>

<span class="shade {level}" {title}></span>

<style>
	.shade {
		display: block;
		width: var(--cell);
		height: var(--cell);
		border-radius: 3px;
		box-sizing: border-box;
	}

	.full {
		background: #e3ddd1;
	}
	.high {
		background: #ebc48d;
	}
	.warning {
		background: #c9862e;
	}
	.low {
		background: #7a3410;
	}
	.unknown {
		background: var(--color-surface-sunken);
		border: 1px dotted var(--color-ink-muted);
	}
	.missing {
		border: 1px dashed var(--color-line-strong);
	}
	/* Quieter than every published shade, so the archive's dates still stand out. */
	.outside {
		background: var(--color-surface-sunken);
	}

	/* On a dark page the shades brighten as coverage falls, so trouble still stands out. */
	:global(:root[data-theme='dark']) .full {
		background: #3a342c;
	}
	:global(:root[data-theme='dark']) .high {
		background: #6e5534;
	}
	:global(:root[data-theme='dark']) .warning {
		background: #b8812f;
	}
	:global(:root[data-theme='dark']) .low {
		background: #ecb46e;
	}
</style>
