<script lang="ts">
	import { page } from '$app/state';
	import { user } from '$lib/stores/user';
	import { cc1101Status } from '$lib/stores/cc1101.svelte';
	import { notifications } from '$lib/components/toasts/notifications';
	import { switchRadio } from '$lib/utils/radio';
	import RadioOffCountdown from '$lib/components/RadioOffCountdown.svelte';
	import IconEarOff from '~icons/tabler/ear-off';
	import IconEar from '~icons/tabler/ear';

	// Switching the radio is for administrators (or every user without security)
	let maySwitch = $derived(!page.data.features.security || $user.admin);
	let busy = $state(false);

	async function switchOn() {
		busy = true;
		try {
			cc1101Status.set(
				await switchRadio(
					page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					true
				)
			);
			notifications.success('Radio switched on again.', 3000);
		} catch (error) {
			notifications.error(
				error instanceof Error ? error.message : 'The radio could not be switched on.',
				5000
			);
		} finally {
			busy = false;
		}
	}
</script>

<!-- Shown on every page while the radio is switched off: a gateway that does not listen reports
     no alarm, and nobody should have to look for the reason. -->
{#if cc1101Status.off}
	<div
		class="bg-error text-error-content flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2"
		role="alert"
		data-radio-off
	>
		<IconEarOff class="h-6 w-6 shrink-0" />
		<div class="min-w-40 flex-1">
			<span class="font-bold">Radio off</span>
			<span>- no alarms are received, nothing is sent.</span>
			<span class="whitespace-nowrap">On again in <RadioOffCountdown />.</span>
		</div>
		{#if maySwitch}
			<button class="btn btn-sm" onclick={switchOn} disabled={busy}>
				<IconEar class="h-5 w-5" />
				Switch On
			</button>
		{/if}
	</div>
{/if}
