<script lang="ts">
	import { resolve } from '$app/paths';

	const REPO_URL = 'https://github.com/seankim658/chicago-lamp';
	const ISSUES_URL = 'https://github.com/seankim658/chicago-lamp/issues';
	const CTA_DEVELOPERS_URL = 'https://www.transitchicago.com/developers/';
	const CTA_GTFS_URL = 'https://www.transitchicago.com/developers/gtfs/';
</script>

<footer class="border-t border-line-subtle">
	<div class="mx-auto max-w-[82.5rem] px-6 py-6 sm:px-12">
		<div class="flex flex-col items-baseline gap-8 md:flex-row md:justify-between">
			<div class="md:max-w-sm">
				<a href={resolve('/')} class="font-serif text-lg text-ink-primary hover:text-accent">
					Chicago LAMP
				</a>
				<p class="mt-1 text-sm text-ink-muted">
					An open archive of observed CTA bus and 'L' train stop events.
				</p>
			</div>

			<div class="flex gap-14">
				<div>
					<h2 class="text-xs font-medium tracking-wider text-ink-muted uppercase">Project</h2>
					<ul class="mt-3 space-y-1.5 text-sm">
						<li>
							<a href={resolve('/docs')} class="text-ink-secondary hover:text-accent">Docs</a>
						</li>
						<li>
							<a href={resolve('/data')} class="text-ink-secondary hover:text-accent">Data</a>
						</li>
						<li>
							<a href={resolve('/station-check')} class="text-ink-secondary hover:text-accent">
								Record
							</a>
						</li>
					</ul>
				</div>
				<div>
					<h2 class="text-xs font-medium tracking-wider text-ink-muted uppercase">Source</h2>
					<ul class="mt-3 space-y-1.5 text-sm">
						<li>
							<a
								href={REPO_URL}
								target="_blank"
								rel="noopener noreferrer"
								class="text-ink-secondary hover:text-accent"
							>
								GitHub
							</a>
						</li>
						<li>
							<a
								href={ISSUES_URL}
								target="_blank"
								rel="noopener noreferrer"
								class="text-ink-secondary hover:text-accent"
							>
								Issues
							</a>
						</li>
					</ul>
				</div>
				<div>
					<h2 class="text-xs font-medium tracking-wider text-ink-muted uppercase">CTA</h2>
					<ul class="mt-3 space-y-1.5 text-sm">
						<li>
							<a
								href={CTA_DEVELOPERS_URL}
								target="_blank"
								rel="noopener noreferrer"
								class="text-ink-secondary hover:text-accent"
							>
								Developer Center
							</a>
						</li>
						<li>
							<a
								href={CTA_GTFS_URL}
								target="_blank"
								rel="noopener noreferrer"
								class="text-ink-secondary hover:text-accent"
							>
								CTA GTFS
							</a>
						</li>
					</ul>
				</div>
			</div>
		</div>

		<p class="mt-6 text-xs text-ink-muted">
			The data is provided by the Chicago Transit Authority. It is subject to CTA's Developer
			License Agreement and is not endorsed by CTA.
		</p>
	</div>
</footer>
