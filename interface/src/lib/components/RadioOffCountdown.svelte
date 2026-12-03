<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { cc1101Status } from '$lib/stores/cc1101.svelte';
	import { formatRemaining } from '$lib/utils/radio';

	// Time until the radio comes back by itself. The gateway says how long is left with every
	// status; in between this counts down on its own.
	let now = $state(Date.now());
	let timer: ReturnType<typeof setInterval> | undefined;

	onMount(() => {
		timer = setInterval(() => (now = Date.now()), 1000);
	});

	onDestroy(() => clearInterval(timer));

	let remaining = $derived(Math.max(0, (cc1101Status.offUntil - now) / 1000));
</script>

<span class="font-mono tabular-nums" data-radio-off-remaining>{formatRemaining(remaining)}</span>
