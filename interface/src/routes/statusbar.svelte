<script lang="ts">
	import { page } from '$app/state';
	import { telemetry } from '$lib/stores/telemetry';
	import { modals } from 'svelte-modals';
	import { user } from '$lib/stores/user';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import WiFiOff from '~icons/tabler/wifi-off';
	import Hamburger from '~icons/tabler/menu-2';
	import Power from '~icons/tabler/power';
	import Cancel from '~icons/tabler/x';
	import RssiIndicator from '$lib/components/RSSIIndicator.svelte';
	import BatteryIndicator from '$lib/components/BatteryIndicator.svelte';
	import UpdateIndicator from '$lib/components/UpdateIndicator.svelte';
	import PlugConnected from '~icons/tabler/plug-connected';
	import PlugConnectedX from '~icons/tabler/plug-connected-x';
	import AlarmStatus from '$lib/components/AlarmStatus.svelte';
	import AlarmBlockingTimer from '$lib/components/AlarmBlockingTimer.svelte';
	import RadioIndicator from '$lib/components/RadioIndicator.svelte';
	import RadioOffBanner from '$lib/components/RadioOffBanner.svelte';

	async function postSleep() {
		const response = await fetch('/rest/sleep', {
			method: 'POST',
			headers: {
				Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic'
			}
		});
	}

	function confirmSleep() {
		modals.open(ConfirmDialog, {
			title: 'Confirm Power Down',
			message: 'Are you sure you want to switch off the device?',
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Switch Off', icon: Power }
			},
			onConfirm: () => {
				modals.close();
				postSleep();
			}
		});
	}
</script>

<!-- The status bar and, while the radio is switched off, the banner below it stay on top together -->
<div class="sticky top-0 z-10 drop-shadow-lg">
<div class="navbar bg-base-300 h-12 min-h-fit lg:h-16">
	<div class="flex flex-1">
		<!-- Page Hamburger Icon here -->
		<label for="main-menu" class="btn btn-ghost btn-circle btn-sm drawer-button lg:hidden"
			><Hamburger class="h-6 w-auto" /></label
		>
		<span class="px-2 text-xl font-bold lg:text-2xl">{page.data.title}</span>
	</div>
	<div class="flex flex-none px-1">
		<AlarmBlockingTimer />
	</div>
	<div class="indicator flex flex-none px-1">
		<UpdateIndicator />
	</div>
	<div class="flex flex-none px-1">
		<AlarmStatus />
	</div>
	<div class="flex flex-none px-1">
		<RadioIndicator />
	</div>
	<div class="flex flex-none px-1">
		{#if $telemetry.rssi.disconnected}
			<WiFiOff class="h-7 w-7" />
		{:else}
			<RssiIndicator
				showDBm={false}
				rssi_dbm={$telemetry.rssi.rssi}
				ssid={$telemetry.rssi.ssid}
				class="h-7 w-7"
			/>
		{/if}
	</div>

	{#if page.data.features.battery}
		<div class="flex flex-none px-1">
			<BatteryIndicator
				charging={$telemetry.battery.charging}
				soc={$telemetry.battery.soc}
				class="h-7 w-7"
			/>
		</div>
	{/if}

	{#if page.data.features.sleep && (!page.data.features.security || $user.admin)}
		<div class="flex flex-none px-1">
			<button class="btn btn-square btn-ghost h-9 w-10" onclick={confirmSleep}>
				<Power class="h-9 w-9" />
			</button>
		</div>
	{/if}
</div>
<RadioOffBanner />
</div>
