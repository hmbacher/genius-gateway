<script lang="ts">
	import { modals, type ModalProps } from 'svelte-modals';
	import type { Component } from 'svelte';
	import type { Action } from 'svelte/action';
	import { fly } from 'svelte/transition';
	import type { AlarmLine } from '$lib/types/models';
	import { AlarmLineAcquisition, AlarmLineCodeSource } from '$lib/types/enums';
	import { geniusDevices } from '$lib/stores/geniusDevices.svelte';
	import { LINE_SETTING_CODES, detectorLineCodes, isValidLineCode, lineCodeText } from '$lib/genius/line';
	import FieldError from '$lib/components/FieldError.svelte';
	import ColorPicker from '$lib/components/ColorPicker.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import { LINE_COLORS, hardToSeeWarning, isColor } from '$lib/genius/lineColors';
	import { inRange, hasLength } from '$lib/utils/validators';
	import Cancel from '~icons/tabler/x';
	import Save from '~icons/tabler/device-floppy';

	// provided by <Modals />

	interface Props extends ModalProps {
		title: string;
		existingAlarmLines: AlarmLine[];
		onSaveAlarmLine: any;
		alarmLine?: AlarmLine;
		titleIcon?: Component<{ class?: string }>;
	}

	let {
		isOpen,
		title,
		onSaveAlarmLine,
		existingAlarmLines,
		titleIcon: TitleIcon,
		alarmLine: _alarmLine = {
			id: 0,
			name: '',
			created: new Date(),
			acquisition: AlarmLineAcquisition.Manual // Default to manually added
		}
	}: Props = $props();

	// Make passed object reactive in EditAlarmLine modal
	// https://github.com/sveltejs/svelte/issues/12320
	let alarmLine = $state(_alarmLine);

	const _orgID = $state.snapshot(alarmLine.id);

	// Line setting: -1 = automatic (from the smoke detectors), otherwise a line code. A setting taken
	// from a radio packet stays one as long as it is not changed here.
	const _orgSource = alarmLine.lineCodeSource ?? AlarmLineCodeSource.Automatic;
	const _orgCode = alarmLine.lineCode;
	const _orgFixed =
		_orgSource !== AlarmLineCodeSource.Automatic && _orgCode !== undefined && isValidLineCode(_orgCode);
	let lineSetting = $state<number>(_orgFixed ? (_orgCode as number) : -1);

	const automaticText = $derived.by(() => {
		const codes = detectorLineCodes(_orgID, geniusDevices.devices);
		if (codes.length === 0) return 'A.0, not known from the smoke detectors';
		if (codes.length > 1) return `${lineCodeText(codes[0])}, smoke detectors set differently`;
		return `${lineCodeText(codes[0])}, from the smoke detectors`;
	});

	function applyLineSetting() {
		if (lineSetting < 0) {
			alarmLine.lineCodeSource = AlarmLineCodeSource.Automatic;
			alarmLine.lineCode = undefined;
		} else if (_orgSource === AlarmLineCodeSource.Packet && lineSetting === _orgCode) {
			alarmLine.lineCodeSource = AlarmLineCodeSource.Packet; // unchanged
			alarmLine.lineCode = lineSetting;
		} else {
			alarmLine.lineCodeSource = AlarmLineCodeSource.Manual;
			alarmLine.lineCode = lineSetting;
		}
	}

	const minID = 0x00000001;
	const maxID = 0xfffffffe;
	const minNameLength = 1;
	const maxNameLength = 100;

	const idRangeError = $derived(!inRange(alarmLine.id, minID, maxID));
	const idExistsError = $derived(
		existingAlarmLines.some((line) => line.id === alarmLine.id) && alarmLine.id !== _orgID
	);
	const nameError = $derived(!hasLength(alarmLine.name, minNameLength, maxNameLength));
	// Colour: offered for a line the gateway has (it proposed one); a new line gets its colour from
	// the gateway
	const hasColor = isColor(alarmLine.color);
	let color = $state(hasColor ? (alarmLine.color as string) : LINE_COLORS[0]);
	let colorError = $state(false);
	const takenColors = $derived(
		Object.fromEntries(
			existingAlarmLines
				.filter((line) => line.id !== _orgID && isColor(line.color))
				.map((line) => [(line.color as string).toLowerCase(), line.name])
		)
	);
	const hasErrors = $derived(idRangeError || idExistsError || nameError || (hasColor && colorError));

	/** For auto-discovered lines the ID is fixed and cannot be edited. Resolves to a human-readable
	 *  source label when so (used for the lock hint), or null when the ID is freely editable. */
	const discoveredVia = $derived(
		alarmLine.acquisition === AlarmLineAcquisition.Acoustic
			? 'acoustic readout'
			: alarmLine.acquisition === AlarmLineAcquisition.GeniusPacket
				? 'Genius radio packet'
				: alarmLine.acquisition === AlarmLineAcquisition.SignalProbe
					? 'signal probe'
					: null
	);

	const focus: Action = (node) => {
		// the node has been mounted in the DOM
		node.focus();
	};

	const titleId = `edit-alarm-line-title-${Math.random().toString(36).slice(2)}`;
</script>

{#if isOpen}
	<div
		role="dialog"
		aria-modal="true"
		aria-labelledby={titleId}
		class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4"
		transition:fly={{ y: 50 }}
	>
		<div
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-full w-full max-w-md flex-col justify-between overflow-y-auto overscroll-contain p-4 shadow-lg *:shrink-0 md:w-[28rem]"
		>
			<h2
				id={titleId}
				class="text-base-content flex items-center gap-2 text-start text-2xl font-bold"
			>
				{#if TitleIcon}<TitleIcon class="text-primary h-7 w-7 flex-shrink-0" />{/if}{title}
			</h2>
			<div class="divider my-2"></div>
			<form
				class="fieldset"
				onsubmit={(e) => {
					e.preventDefault();
					applyLineSetting();
					if (hasColor) alarmLine.color = color;
					onSaveAlarmLine(alarmLine);
				}}
				novalidate
			>
				<div class="flex flex-col gap-2">
					<div class="flex-1">
						<label class="label" for="AlarmLineID">ID</label>
						<label
							for="AlarmLineID"
							class="input input-bordered w-full {idRangeError || idExistsError ? 'border-error border-2' : ''}"
						>
							<input
								type="number"
								placeholder="Provide a unique ID for the alarm line"
								min={minID}
								max={maxID}
								required
								disabled={discoveredVia !== null || alarmLine.registered === true}
								class=""
								bind:value={alarmLine.id}
								id="AlarmLineID"
								use:focus
							/>
						</label>
						{#if alarmLine.registered === true}
							<label for="AlarmLineID" class="label">
								<span class="text-wrap pl-1">The ID of a registered alarm line cannot be changed.</span>
							</label>
						{:else if discoveredVia !== null}
							<label for="AlarmLineID" class="label">
								<span class="text-wrap pl-1">
									IDs of alarm lines discovered via {discoveredVia} cannot be changed.
								</span>
							</label>
						{:else}
							<FieldError show={idRangeError} message="The alarm line ID must be a valid number between {minID} and {maxID}." />
							<FieldError show={idExistsError} message="An alarm line with this ID is on the list already." />
						{/if}
					</div>
					<div class="flex-1">
						<label class="label" for="AlarmLineName">Name</label>
						<input
							type="text"
							placeholder="Provide a name for the alarm line"
							min="1"
							max="30"
							required
							class="input input-bordered invalid:border-error w-full invalid:border-2"
							bind:value={alarmLine.name}
							id="AlarmLineName"
						/>
						<FieldError show={nameError} message="Please set a name of length between {minNameLength} and {maxNameLength} characters." />
					</div>
					<div class="flex-1">
						<div class="flex items-center gap-1">
							<label class="label" for="AlarmLineSetting">Line Setting</label>
							<InfoPopover class="-my-1" label="About the line setting">
								<p>
									The line the radio modules are set to with their rotary switches. Line test, fire alarm
									and commissioning are sent for it - modules set to another line ignore them.
								</p>
								<p class="mt-1">FM Basis X is fixed to A.0.</p>
							</InfoPopover>
						</div>
						<select class="select select-bordered w-full" id="AlarmLineSetting" bind:value={lineSetting}>
							<option value={-1}>Automatic ({automaticText})</option>
							{#each LINE_SETTING_CODES as code}
								<option value={code}
									>{lineCodeText(code)}{_orgSource === AlarmLineCodeSource.Packet && code === _orgCode
										? ' (from a radio packet)'
										: ''}</option
								>
							{/each}
						</select>
					</div>
					{#if hasColor}
						<div class="flex-1">
							<label class="label" for="AlarmLineColor">Colour</label>
							<ColorPicker
								id="AlarmLineColor"
								bind:value={color}
								bind:invalid={colorError}
								swatches={LINE_COLORS}
								taken={takenColors}
								warn={hardToSeeWarning}
							/>
							<FieldError show={colorError} message="Please give the colour as #rrggbb." />
						</div>
					{:else}
						<p class="text-base-content/60 pl-1 text-xs" data-testid="new-line-note">
							A new alarm line is not registered yet: you are asked to adopt it next.
						</p>
					{/if}
				</div>

				<div class="divider my-2"></div>
				<div class="flex justify-end gap-2">
					<button
						class="btn btn-neutral text-neutral-content inline-flex items-center"
						onclick={() => {
							modals.close(1);
						}}
						type="button"
					>
						<Cancel class="mr-2 h-5 w-5" />
						<span>Cancel</span>
					</button>
					<button
						class="btn btn-primary text-primary-content inline-flex items-center"
						type="submit"
						disabled={hasErrors}
					>
						<Save class="mr-2 h-5 w-5" />
						<span>Save</span>
					</button>
				</div>
			</form>
		</div>
	</div>
{/if}
