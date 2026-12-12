<script lang="ts">
	import Loader from '~icons/tabler/loader-2';

	// No text by default: the spinner says "loading" by itself. A text names what is waited for.
	let { text = '' } = $props();

</script>

<div class="flex w-full flex-col items-center justify-center p-6">
	<Loader class="text-primary h-14 w-auto animate-spin stroke-2" />
	{#if text}<p class="text-xl">{text}</p>{/if}
</div>
