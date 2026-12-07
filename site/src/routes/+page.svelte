<script lang="ts">
	import { resolve } from '$app/paths';
</script>

<svelte:head>
	<title>Chicago LAMP</title>
</svelte:head>

<h1>Chicago LAMP</h1>

<p>
	Chicago LAMP is an open archive of observed CTA bus and 'L' train stop events. It keeps every
	position CTA's real-time feeds report and turns them into daily files of arrivals, departures and
	travel times.
</p>

<ul>
	<li><a href={resolve('/guide')}>How the data is made</a>, and what it can and can't tell you.</li>
	<li><a href={resolve('/data-dictionary')}>The data dictionary</a>, what each column holds.</li>
</ul>
