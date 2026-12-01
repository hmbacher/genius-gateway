<script lang="ts">
	import { user } from '$lib/stores/user';
	import { goto } from '$app/navigation';
	import PinConfig from './PinConfig.svelte';
	import RadioOff from './RadioOff.svelte';
	import Reception from './Reception.svelte';
</script>

{#if $user.admin}
	<div class="mx-0 my-1 flex flex-col space-y-4 sm:mx-8 sm:my-8">
		<PinConfig />
		<RadioOff />
		<Reception />
	</div>
{:else}
	{goto('/')}
{/if}
