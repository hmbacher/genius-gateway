<script lang="ts">
	import { onMount } from 'svelte';
	import { slide } from 'svelte/transition';
	import { cubicOut } from 'svelte/easing';
	import { user } from '$lib/stores/user';
	import { page } from '$app/state';
	import { notifications } from '$lib/components/toasts/notifications';
	import Collapsible from '$lib/components/Collapsible.svelte';
	import Spinner from '$lib/components/Spinner.svelte';
	import DirtyMarker from '$lib/components/DirtyMarker.svelte';
	import DirtyField from '$lib/components/DirtyField.svelte';
	import { createDirtyState } from '$lib/utils/dirtyState.svelte';
	import { isDiscoveryPrefix } from '$lib/utils/validators';
	import { watchHaEntityRename } from '$lib/stores/haEntityRename.svelte';
	import FieldError from '$lib/components/FieldError.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import { fetchHaConflicts, conflictLabel, otherGateways, type HaConflict } from '$lib/genius/haConflicts';
	import HomeAssistant from '~icons/tabler/smart-home';
	import IconWarning from '~icons/tabler/alert-triangle';
	import type { HASettings } from '$lib/types/models';

	const f = createDirtyState<HASettings>({
		enabled: false,
		discovery_prefix: 'homeassistant/',
		device_name: '',
		manufacturer: '',
		model: '',
		rename_entity_ids: false,
		own_devices: false
	});

	// Smoke detectors and alarm lines another gateway publishes to Home Assistant as well
	let conflicts = $state<HaConflict[]>([]);

	function authorization() {
		return page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic';
	}

	async function getConflicts() {
		conflicts = (await fetchHaConflicts(authorization()))?.conflicts ?? [];
	}

	async function getHASettings() {
		try {
			const response = await fetch('/rest/haSettings', {
				method: 'GET',
				headers: {
					Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
			f.reset(await response.json());
		} catch (error) {
			console.error('Error:', error);
		}
		await getConflicts();
		return;
	}

	const discoveryPrefixError = $derived(!isDiscoveryPrefix(f.current.discovery_prefix ?? ''));
	const deviceNameError = $derived((f.current.device_name ?? '').length > 64);
	const manufacturerError = $derived((f.current.manufacturer ?? '').length > 64);
	const modelError = $derived((f.current.model ?? '').length > 64);
	const hasError = $derived(discoveryPrefixError || deviceNameError || manufacturerError || modelError);

	// True while the settings are being sent: switching the integration off removes every
	// entity from Home Assistant before the gateway answers, which takes a few seconds.
	let applying = $state(false);

	async function postHASettings() {
		applying = true;
		try {
			const response = await fetch('/rest/haSettings', {
				method: 'POST',
				headers: {
					Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				},
				body: JSON.stringify(f.current)
			});
			if (response.status == 200) {
				notifications.success('Home Assistant settings updated.', 3000);
				f.reset(await response.json());
				await getConflicts();
			} else {
				notifications.error('Updating Home Assistant settings failed.', 3000);
			}
		} catch (error) {
			console.error('Error:', error);
		} finally {
			applying = false;
		}
		return;
	}

	function handleSubmit() {
		if (!hasError && !applying) {
			postHASettings();
		}
	}

	// Applying the settings can rename the entities of all smoke detectors. The gateway
	// reports that through a WebSocket event; this shows the progress dialog for it.
	onMount(() => watchHaEntityRename());
</script>

{#await getHASettings()}
	<Spinner />
{:then _}
	<Collapsible open={false} class="shadow-lg" isDirty={f.anyDirty} onRevert={() => f.revertAll()}>
		{#snippet icon()}
			<HomeAssistant class="h-6 w-6" />
		{/snippet}
		{#snippet title()}
			<span>Home Assistant Integration</span>
		{/snippet}
		<form
			class="fieldset"
			onsubmit={(e) => {
				e.preventDefault();
				handleSubmit();
			}}
			novalidate
			transition:slide|local={{ duration: 300, easing: cubicOut }}
		>
			{#if conflicts.length > 0}
				<div class="alert alert-warning my-2 shadow-lg" data-testid="ha-conflicts">
					<IconWarning class="h-6 w-6 shrink-0 stroke-current" />
					<span
						>{otherGateways(conflicts).length === 1
							? `Another gateway (${otherGateways(conflicts)[0]})`
							: 'Another gateway'} publishes to Home Assistant as well:
						<strong>{conflicts.map(conflictLabel).join(', ')}</strong>. Home Assistant follows only one
						of the gateways. Switch on <em>Separate devices for this gateway</em> on one of them.</span
					>
				</div>
			{/if}
			<div class="grid w-full grid-cols-1 content-center gap-x-4 gap-y-2 px-4">
				<div class="flex items-center w-full mt-2">
					<div class="self-stretch bg-red-300 transition-all duration-200 ease-out {f.isDirty('enabled') ? 'w-1 mr-2' : 'w-0'}"></div>
					<label class="label cursor-pointer justify-start gap-2 items-center">
						<input type="checkbox" class="toggle toggle-primary shrink-0" bind:checked={f.current.enabled} />
						<div class="flex items-center gap-2">
							<span>Enable Home Assistant Integration</span>
							<DirtyMarker dirty={f.isDirty('enabled')} onrevert={() => f.revert('enabled')} />
						</div>
					</label>
					<InfoPopover class="ml-1" label="About the Home Assistant integration">
						<p>
							The gateway, its smoke detectors and its alarm lines appear in Home Assistant by
							themselves, with their diagnostic values and the firmware update. Needs the MQTT
							connection to the broker Home Assistant uses.
						</p>
					</InfoPopover>
				</div>

				<div>
					<label class="label" for="discovery_prefix">Discovery Prefix</label>
					<DirtyField dirty={f.isDirty('discovery_prefix')} onrevert={() => f.revert('discovery_prefix')}>
						<input
							type="text"
							class="input w-full pr-10 {discoveryPrefixError ? 'border-error border-2' : ''}"
							bind:value={f.current.discovery_prefix}
							id="discovery_prefix"
							minlength="1"
							maxlength="64"
							required
						/>
					</DirtyField>
					<FieldError show={discoveryPrefixError} message="Must be 1–64 characters (a–z, A–Z, 0–9, -, _, ., /). No leading slash or double slashes." />
				</div>

				<div>
					<label class="label" for="device_name">Device Name</label>
					<DirtyField dirty={f.isDirty('device_name')} onrevert={() => f.revert('device_name')}>
						<input
							type="text"
							class="input w-full pr-10 {deviceNameError ? 'border-error border-2' : ''}"
							bind:value={f.current.device_name}
							id="device_name"
							maxlength="64"
							placeholder="(empty falls back to firmware name: {page.data.appName})"
						/>
					</DirtyField>
					<FieldError show={deviceNameError} message="Device name is limited to 64 characters." />
				</div>

				<div>
					<label class="label" for="manufacturer">Manufacturer</label>
					<DirtyField dirty={f.isDirty('manufacturer')} onrevert={() => f.revert('manufacturer')}>
						<input
							type="text"
							class="input w-full pr-10 {manufacturerError ? 'border-error border-2' : ''}"
							bind:value={f.current.manufacturer}
							id="manufacturer"
							maxlength="64"
						/>
					</DirtyField>
					<FieldError show={manufacturerError} message="Manufacturer is limited to 64 characters." />
				</div>

				<div>
					<label class="label" for="model">Model</label>
					<DirtyField dirty={f.isDirty('model')} onrevert={() => f.revert('model')}>
						<input
							type="text"
							class="input w-full pr-10 {modelError ? 'border-error border-2' : ''}"
							bind:value={f.current.model}
							id="model"
							maxlength="64"
						/>
					</DirtyField>
					<FieldError show={modelError} message="Model is limited to 64 characters." />
				</div>

				<div class="flex items-center w-full mt-2">
					<div class="self-stretch bg-red-300 transition-all duration-200 ease-out {f.isDirty('rename_entity_ids') ? 'w-1 mr-2' : 'w-0'}"></div>
					<label class="label min-w-0 cursor-pointer justify-start gap-2 items-center whitespace-normal">
						<input type="checkbox" class="toggle toggle-primary shrink-0" bind:checked={f.current.rename_entity_ids} />
						<div class="flex items-center gap-2">
							<span>Update entity IDs when a detector's location changes</span>
							<DirtyMarker dirty={f.isDirty('rename_entity_ids')} onrevert={() => f.revert('rename_entity_ids')} />
						</div>
					</label>
					<InfoPopover class="ml-1 shrink-0" label="About entity IDs that follow the location" placement="top-end">
						<p>
							Switched on, smoke detectors are named after their location in Home Assistant, and
							their entity IDs follow it: changing the location of a smoke detector renames its
							entities there.
						</p>
						<p class="mt-2">
							Switched off, they carry the name of their model, and Home Assistant keeps the entity
							IDs it gave them once.
						</p>
					</InfoPopover>
				</div>
				{#if f.current.rename_entity_ids && f.isDirty('rename_entity_ids')}
					<div
						class="alert alert-warning shadow-lg"
						data-testid="ha-rename-warning"
						transition:slide|local={{ duration: 300, easing: cubicOut }}
					>
						<IconWarning class="h-6 w-6 shrink-0 stroke-current" />
						<span
							>Applying this renames the entities of all smoke detectors in Home Assistant at once.
							Automations, scripts and dashboards that use the old entity IDs must be updated.</span
						>
					</div>
				{/if}

				<div class="flex items-center w-full mt-2">
					<div class="self-stretch bg-red-300 transition-all duration-200 ease-out {f.isDirty('own_devices') ? 'w-1 mr-2' : 'w-0'}"></div>
					<label class="label cursor-pointer justify-start gap-2 items-center">
						<input type="checkbox" class="toggle toggle-primary shrink-0" bind:checked={f.current.own_devices} />
						<div class="flex items-center gap-2">
							<span>Separate devices for this gateway</span>
							<DirtyMarker dirty={f.isDirty('own_devices')} onrevert={() => f.revert('own_devices')} />
						</div>
					</label>
					<InfoPopover class="ml-1" label="About separate devices" placement="top-start">
						<p>
							For more than one gateway on the same Home Assistant: gateways that know the same smoke
							detector or alarm line would otherwise share one device there, and Home Assistant would
							follow only one of them.
						</p>
						<p class="mt-2">
							Switched on, the smoke detectors and alarm lines of this gateway are devices of their own
							in Home Assistant, and their entity IDs start with the device name of this gateway. Give
							each gateway a device name of its own first.
						</p>
					</InfoPopover>
				</div>
				{#if f.isDirty('own_devices')}
					<div
						class="alert alert-warning shadow-lg"
						transition:slide|local={{ duration: 300, easing: cubicOut }}
					>
						<IconWarning class="h-6 w-6 shrink-0 stroke-current" />
						<span
							>Applying this removes the smoke detectors and alarm lines of this gateway from Home
							Assistant and adds them again. What was set for them there - areas, names, entity IDs -
							is lost. Automations, scripts and dashboards that use them must be updated.</span
						>
					</div>
				{/if}
			</div>
			<div class="divider mb-2 mt-0"></div>
			<div class="mx-4 flex flex-wrap justify-end gap-2">
				<button
					class="btn btn-primary"
					disabled={!f.anyDirty || hasError || applying}
					type="submit"
				>
					{#if applying}
						<span class="loading loading-spinner loading-sm"></span>
					{/if}
					Apply Settings</button
				>
			</div>
		</form>
	</Collapsible>
{/await}
