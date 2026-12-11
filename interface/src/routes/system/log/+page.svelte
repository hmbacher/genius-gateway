<script lang="ts">
	import { page } from '$app/state';
	import { user } from '$lib/stores/user';
	import LogView from './LogView.svelte';
	import LogSettings from './LogSettings.svelte';

	const isAdmin = $derived(!page.data.features.security || $user.admin);
</script>

<div
	class="mx-0 my-1 flex flex-col space-y-4
     sm:mx-8 sm:my-8"
>
	<LogView {isAdmin} />
	{#if isAdmin}
		<LogSettings />
	{/if}
</div>
