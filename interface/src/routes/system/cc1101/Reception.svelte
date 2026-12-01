<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { page } from '$app/state';
	import { user } from '$lib/stores/user';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import IconAntenna from '~icons/tabler/antenna';
	import IconAlert from '~icons/tabler/alert-triangle';

	// What the reception counted since the start of the gateway (GET /rest/cc1101/statistics)
	type Statistics = {
		uptime: number;
		packets: number;
		repetitions: number;
		checksumErrors: number;
		fifoOverflows: number;
		receiverRestarts: number;
		notHandled: number;
		notLogged: number;
	};

	const REFRESH_MS = 5000;

	let statistics = $state<Statistics | null>(null);
	let failed = $state(false);
	let timer: ReturnType<typeof setInterval> | undefined;

	async function load() {
		try {
			const response = await fetch('/rest/cc1101/statistics', {
				headers: {
					Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic'
				}
			});
			if (!response.ok) throw new Error(String(response.status));
			statistics = await response.json();
			failed = false;
		} catch {
			failed = true;
		}
	}

	onMount(() => {
		load();
		timer = setInterval(load, REFRESH_MS);
	});
	onDestroy(() => clearInterval(timer));

	const count = (n: number) => n.toLocaleString('en-US');

	function since(seconds: number): string {
		const days = Math.floor(seconds / 86400);
		const hours = Math.floor((seconds % 86400) / 3600);
		const minutes = Math.floor((seconds % 3600) / 60);
		if (days > 0) return `${days} d ${hours} h`;
		if (hours > 0) return `${hours} h ${minutes} min`;
		if (minutes > 0) return `${minutes} min`;
		return `${seconds} s`;
	}

	// `alert`: a number above zero that should not be
	let rows = $derived(
		statistics
			? [
					{
						key: 'packets',
						label: 'Packets received',
						value: statistics.packets,
						note: 'Read from the radio chip with a correct checksum.',
						alert: false
					},
					{
						key: 'repetitions',
						label: 'Of these, repetitions',
						value: statistics.repetitions,
						note: 'Copies of the packet before them - a message is sent some hundred times. Counted, not handled again.',
						alert: false
					},
					{
						key: 'checksumErrors',
						label: 'Packets with a wrong checksum',
						value: statistics.checksumErrors,
						note: 'Damaged on the air, for instance by another transmitter. Dropped.',
						alert: false
					},
					{
						key: 'fifoOverflows',
						label: 'Receive buffer overflows',
						value: statistics.fifoOverflows,
						note: 'More came in than the radio chip holds. Noise that looks like the start of a long packet does that, too.',
						alert: false
					},
					{
						key: 'receiverRestarts',
						label: 'Receiver restarts',
						value: statistics.receiverRestarts,
						note: 'The receive buffer was emptied and the receiver started again, after an overflow or a read that failed.',
						alert: false
					},
					{
						key: 'notHandled',
						label: 'Packets not handled',
						value: statistics.notHandled,
						note: 'Received, but the queue to the task that handles the packets was full.',
						alert: statistics.notHandled > 0
					},
					{
						key: 'notLogged',
						label: 'Packets not sent to logger clients',
						value: statistics.notLogged,
						note: 'A client of the WebSocket logger did not take the packets as fast as they came.',
						alert: false
					}
				]
			: []
	);
</script>

<!-- The explanations open below their icon: they must not be cut off at the edge of the card -->
<SettingsCard collapsible={false} overflowX="visible" overflowY="visible">
	{#snippet icon()}
		<IconAntenna class="h-6 w-6" />
	{/snippet}
	{#snippet title()}
		<span class="inline-flex items-center gap-1">
			Reception
			<InfoPopover label="About the reception counters">
				<p>
					What the gateway counted while receiving, since its start. Wrong checksums and a few
					overflows are normal on a radio band shared with other devices; packets that were not
					handled are not.
				</p>
			</InfoPopover>
		</span>
	{/snippet}

	<div class="flex w-full flex-col space-y-3" data-radio-statistics>
		{#if statistics}
			<div class="divide-base-300 flex flex-col divide-y">
				{#each rows as row (row.key)}
					<div class="flex items-center justify-between gap-3 py-1.5" data-statistic={row.key}>
						<span class="inline-flex items-center gap-1 text-sm">
							{row.label}
							<InfoPopover label="About: {row.label}">
								<p>{row.note}</p>
							</InfoPopover>
						</span>
						<span class="font-mono text-sm" class:text-error={row.alert} data-statistic-value>
							{count(row.value)}
						</span>
					</div>
				{/each}
			</div>
			<p class="text-xs opacity-70" data-statistics-since>
				Counted for {since(statistics.uptime)}, since the start of the gateway.
			</p>
		{/if}

		{#if failed}
			<div class="text-error flex items-center text-sm" role="alert" data-statistics-failed>
				<IconAlert class="mr-2 h-4 w-4 shrink-0" />
				<span>The gateway did not answer.</span>
			</div>
		{/if}
	</div>
</SettingsCard>
