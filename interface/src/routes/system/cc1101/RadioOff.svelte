<script lang="ts">
	import { page } from '$app/state';
	import { modals } from 'svelte-modals';
	import { user } from '$lib/stores/user';
	import { cc1101Status } from '$lib/stores/cc1101.svelte';
	import { notifications } from '$lib/components/toasts/notifications';
	import { RADIO_OFF_DURATIONS, switchRadio } from '$lib/utils/radio';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import NoteBox from '$lib/components/NoteBox.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import RadioOffCountdown from '$lib/components/RadioOffCountdown.svelte';
	import IconEarOff from '~icons/tabler/ear-off';
	import IconEar from '~icons/tabler/ear';
	import IconCancel from '~icons/tabler/x';
	import IconAlert from '~icons/tabler/alert-triangle';

	let seconds = $state(30 * 60);
	let busy = $state(false);
	// Why the gateway refused - stays until the next attempt, a toast would be gone too soon
	let refused = $state('');

	// Only a radio that is set up can be switched off
	let ready = $derived(cc1101Status.loaded && cc1101Status.state === 'ok');

	const authorization = () =>
		page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic';

	async function request(on: boolean) {
		busy = true;
		refused = '';
		try {
			cc1101Status.set(await switchRadio(authorization(), on, on ? undefined : seconds));
			if (on) notifications.success('Radio switched on again.', 3000);
		} catch (error) {
			refused = error instanceof Error ? error.message : 'The gateway did not answer.';
		} finally {
			busy = false;
		}
	}

	function confirmOff() {
		const duration = RADIO_OFF_DURATIONS.find((d) => d.seconds === seconds)?.label ?? '';
		modals.open(ConfirmDialog, {
			title: 'Switch radio off',
			message: `For ${duration} the gateway receives no alarms and no status of the smoke detectors, and it sends nothing. Switch the radio off?`,
			labels: {
				cancel: { label: 'Abort', icon: IconCancel },
				confirm: { label: 'Switch Off', icon: IconEarOff }
			},
			onConfirm: () => {
				modals.close();
				request(false);
			}
		});
	}
</script>

<!-- The explanation opens below its icon: it must not be cut off at the edge of the card -->
<SettingsCard collapsible={false} overflowX="visible" overflowY="visible">
	{#snippet icon()}
		<IconEarOff class="h-6 w-6" />
	{/snippet}
	{#snippet title()}
		<span class="inline-flex items-center gap-1">
			Radio Off
			<InfoPopover label="About switching the radio off">
				<p>
					Switches the radio off for a limited time. The gateway then receives no alarms and no
					status of the smoke detectors, and it sends nothing. This is meant for tests in which
					this gateway must not react to radio traffic. The radio comes back by itself when the
					time is up, and with every restart of the gateway.
				</p>
			</InfoPopover>
		</span>
	{/snippet}

	<div class="flex w-full flex-col space-y-4" data-radio-off-card>
		{#if cc1101Status.off}
			<NoteBox tone="warning" icon={IconEarOff}>
				The radio is off. On again in <RadioOffCountdown />.
			</NoteBox>
			<div class="flex flex-wrap justify-end gap-2">
				<button class="btn btn-primary" onclick={() => request(true)} disabled={busy}>
					<IconEar class="h-5 w-5" />
					Switch Radio On
				</button>
			</div>
		{:else}
			<div class="flex flex-wrap items-end justify-between gap-2">
				<div class="form-control">
					<label class="label py-1" for="radio-off-duration">
						<span class="label-text">Off for</span>
					</label>
					<select
						id="radio-off-duration"
						class="select select-bordered w-full sm:w-64"
						bind:value={seconds}
						disabled={!ready || busy}
					>
						{#each RADIO_OFF_DURATIONS as duration}
							<option value={duration.seconds}>{duration.label}</option>
						{/each}
					</select>
				</div>
				<button class="btn btn-primary" onclick={confirmOff} disabled={!ready || busy}>
					<IconEarOff class="h-5 w-5" />
					Switch Radio Off
				</button>
			</div>
		{/if}

		{#if refused}
			<div class="text-error flex items-center text-sm" role="alert" data-radio-off-refused>
				<IconAlert class="mr-2 h-4 w-4 shrink-0" />
				<span>{refused}</span>
			</div>
		{/if}
	</div>
</SettingsCard>
