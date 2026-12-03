<script lang="ts">
	import { modals, type ModalProps } from 'svelte-modals';
	import type { Component } from 'svelte';
	import { fly } from 'svelte/transition';
	import { slide } from 'svelte/transition';
	import { cubicOut } from 'svelte/easing';
	import FieldError from '$lib/components/FieldError.svelte';
	import { inRange, hasLength } from '$lib/utils/validators';
	import type {
		GeniusSmokeDetectorInfo,
		GeniusRadioModuleInfo,
		GeniusDevice
	} from '$lib/types/models';
	import {
		GeniusDeviceRegistration,
		GeniusSmokeDetector,
		GeniusRadioModule
	} from '$lib/types/enums';
	import { geniusDevices } from '$lib/stores/geniusDevices.svelte';
	import DateInput from '$lib/components/DateInput.svelte';
	import {
		LINE_MAJORS,
		LINE_MINORS,
		validMinorsFor,
		validateLine,
		isHMajorAllowed,
		isOldFmModule,
		DEFAULT_LINE_MINOR
	} from '$lib/genius/line';
	import Cancel from '~icons/tabler/x';
	import Save from '~icons/tabler/device-floppy';
	import IconSmokeDetector from '~icons/custom-icons/smoke-detector-m';
	import IconRadioModule from '~icons/custom-icons/radio-module';
	import IconMapPin from '~icons/tabler/map-pin';
	import IconWarning from '~icons/tabler/alert-triangle';
	import InfoCircle from '~icons/tabler/info-circle';
	import IconExclamationCircle from '~icons/tabler/exclamation-circle';

	// provided by <Modals />

	interface Props extends ModalProps {
		title: string;
		onSaveGeniusDevice: (device: GeniusDevice) => void | Promise<void>;
		geniusDevice?: GeniusDevice;
		saveButtonLabel?: string;
		titleIcon?: Component<{ class?: string }>;
		/** True while the gateway renames Home Assistant entity IDs on a location change
		 *  (HA integration enabled and the "update entity IDs" option switched on). */
		haRenamesEntityIds?: boolean;
	}

	let {
		isOpen,
		title,
		onSaveGeniusDevice,
		saveButtonLabel = 'Save',
		titleIcon: TitleIcon,
		haRenamesEntityIds = false,
		geniusDevice: _geniusDevice = {
			id: 0,
			smokeDetector: {
				model: GeniusSmokeDetector.GeniusPlusX,
				sn: 0,
				productionDate: new Date()
			} as GeniusSmokeDetectorInfo,
			radioModule: {
				model: GeniusRadioModule.FmBasisX,
				sn: 0
			} as GeniusRadioModuleInfo,
			location: '',
			registration: GeniusDeviceRegistration.Manual,
			isAlarming: false
		} as GeniusDevice
	}: Props = $props();

	// Make passed object reactive in EditSmokeDetector modal
	// https://github.com/sveltejs/svelte/issues/12320
	let geniusDevice = $state(_geniusDevice);

	const titleId = `edit-smoke-detector-title-${Math.random().toString(36).slice(2)}`;

	// Location the detector is currently saved with; undefined for a detector that does
	// not exist yet. Looked up before a new device gets its ID assigned below.
	const savedLocation = geniusDevices.devices.find((d) => d.id === _geniusDevice.id)?.location;
	// Serial of the radio module when the dialog opened: its alarm line ID is kept while it stays the same.
	const savedRadioModuleSN = _geniusDevice.radioModule.sn;
	// Rotary position when the dialog opened - from a radio packet of the module or entered by hand
	const savedLineCharacter = _geniusDevice.radioModule.lineCharacter;
	const savedLineNumber = _geniusDevice.radioModule.lineNumber;
	const savedLineManual = !!_geniusDevice.radioModule.lineManual;

	// Generate unique device ID with collision detection
	function generateUniqueDeviceId(): number {
		// Use 32-bit unsigned integer arithmetic to match backend (uint32_t)
		let candidateId = Math.floor(Date.now() / 1000) >>> 0; // >>> 0 converts to uint32

		// Simple linear scan for collision detection - efficient for small device counts
		while (geniusDevices.devices.some((device) => device.id === candidateId)) {
			candidateId = (candidateId + 1) >>> 0; // Ensure 32-bit wraparound
		}

		return candidateId;
	}

	// Generate unique ID for new devices (when id is 0 or undefined)
	if (!geniusDevice.id || geniusDevice.id === 0) {
		geniusDevice.id = generateUniqueDeviceId();
	}

	let smokeDetectorModels = [
		{ id: GeniusSmokeDetector.GeniusH, text: 'Genius H' },
		{ id: GeniusSmokeDetector.GeniusHx, text: 'Genius Hx' },
		{ id: GeniusSmokeDetector.GeniusPlus, text: 'Genius Plus' },
		{ id: GeniusSmokeDetector.GeniusPlusX, text: 'Genius Plus X' }
	];

	let radioModuleModels = [
		{ id: GeniusRadioModule.None, text: 'None' },
		{ id: GeniusRadioModule.FmBasis, text: 'FM.Basis' },
		{ id: GeniusRadioModule.FmPro, text: 'FM.Pro' },
		{ id: GeniusRadioModule.FmMcp, text: 'FM.MCP' },
		{ id: GeniusRadioModule.FmBasisX, text: 'FM.Basis X' },
		{ id: GeniusRadioModule.FmProX, text: 'FM.Pro X' }
	];

	const minSN = 1;
	const maxSN = 4294967294;
	const minLocationLength = 1;
	const maxLocationLength = 40;

	const isAutoDetected =
		geniusDevice.registration === GeniusDeviceRegistration.GeniusPacket ||
		geniusDevice.registration === GeniusDeviceRegistration.Acoustic;
	const isAcoustic = geniusDevice.registration === GeniusDeviceRegistration.Acoustic;
	const registrationLabel = isAcoustic ? 'acoustic readout' : 'Genius radio packet';

	const smokeDetectorSNRangeError = $derived(
		!isAutoDetected && !inRange(geniusDevice.smokeDetector.sn, minSN, maxSN)
	);
	const smokeDetectorSNDuplicateError = $derived(
		geniusDevices.devices.some(
			(d) => d.id !== geniusDevice.id && d.smokeDetector.sn === geniusDevice.smokeDetector.sn
		)
	);
	const hasRadioModule = $derived(geniusDevice.radioModule.model !== GeniusRadioModule.None);

	// Old FM modules (FM.Basis / FM.Pro) do not report their line in an acoustic readout. The
	// gateway takes the rotary position from their radio packets; until then it can be entered
	// here. It need not be: LINE_NOT_KNOWN is what the dialog starts with, and saving it stores
	// no position - nothing is recorded as entered by hand that nobody entered.
	const LINE_NOT_KNOWN = '';
	const isOldModule = $derived(hasRadioModule && isOldFmModule(geniusDevice.radioModule.model));
	// The rotary position shown came from a radio packet of this very module
	const lineFromPacket = $derived(
		!!savedLineCharacter && !savedLineManual && geniusDevice.radioModule.sn === savedRadioModuleSN
	);

	let lineMajor = $state<string>(geniusDevice.radioModule.lineCharacter || LINE_NOT_KNOWN);
	let lineMinor = $state(geniusDevice.radioModule.lineNumber ?? DEFAULT_LINE_MINOR);
	const lineKnown = $derived(lineMajor !== LINE_NOT_KNOWN);

	// Keep major/minor valid as the radio module model changes (e.g. H is Pro-only).
	$effect(() => {
		if (isOldModule && lineMajor === 'H' && !isHMajorAllowed(geniusDevice.radioModule.model)) {
			lineMajor = LINE_NOT_KNOWN;
		}
	});
	const availableLineMinors = $derived(
		isOldModule && lineKnown
			? validMinorsFor(lineMajor, geniusDevice.radioModule.model) ?? [...LINE_MINORS]
			: [...LINE_MINORS]
	);
	$effect(() => {
		if (isOldModule && !availableLineMinors.includes(lineMinor)) {
			lineMinor = availableLineMinors[0] ?? DEFAULT_LINE_MINOR;
		}
	});
	const lineError = $derived(
		isOldModule && lineKnown ? validateLine(lineMajor, lineMinor, geniusDevice.radioModule.model) : null
	);
	const radioModuleSNRangeError = $derived(
		!isAutoDetected && hasRadioModule && !inRange(geniusDevice.radioModule.sn, minSN, maxSN)
	);
	const radioModuleSNDuplicateError = $derived(
		hasRadioModule &&
			geniusDevices.devices.some(
				(d) => d.id !== geniusDevice.id && d.radioModule.sn === geniusDevice.radioModule.sn
			)
	);
	const productionDateError = $derived(
		!isAutoDetected &&
			!!geniusDevice.smokeDetector.productionDate &&
			isNaN(geniusDevice.smokeDetector.productionDate.getTime())
	);
	const locationError = $derived(!hasLength(geniusDevice.location, minLocationLength, maxLocationLength));

	// Saving a changed location makes the gateway remove and re-create this detector's
	// entities in Home Assistant. The texts are compared, not the entity-ID slugs, so the
	// warning can show for an edit that ends up not changing the IDs (e.g. upper/lower case).
	const locationRenamesEntities = $derived(
		haRenamesEntityIds && savedLocation !== undefined && geniusDevice.location !== savedLocation
	);
	const hasErrors = $derived(
		smokeDetectorSNRangeError ||
			smokeDetectorSNDuplicateError ||
			radioModuleSNRangeError ||
			radioModuleSNDuplicateError ||
			productionDateError ||
			locationError ||
			!!lineError
	);

	function handleSave() {
		if (!hasErrors) {
			if (!hasRadioModule) {
				geniusDevice.radioModule.sn = 0;
			}
			if (isOldModule) {
				const sameModule = geniusDevice.radioModule.sn === savedRadioModuleSN;
				// A rotary position the module told in a radio packet stays one as long as it is not
				// changed here; anything else shown in the dialog counts as entered by hand.
				const unchangedFromPacket =
					lineFromPacket && lineMajor === savedLineCharacter && lineMinor === savedLineNumber;
				if (lineKnown) {
					geniusDevice.radioModule.lineCharacter = lineMajor;
					geniusDevice.radioModule.lineNumber = lineMinor;
					geniusDevice.radioModule.lineManual = !unchangedFromPacket;
				} else {
					// not known: no position is stored, the gateway takes it from the next radio packet
					geniusDevice.radioModule.lineCharacter = undefined;
					geniusDevice.radioModule.lineNumber = undefined;
					geniusDevice.radioModule.lineManual = false;
				}
				// The alarm line ID was learned from the radio packets of this module and stays. If
				// another module was entered, the gateway learns it again from that module's packets.
				if (!sameModule) {
					geniusDevice.radioModule.lineId = 0;
				}
			}
			onSaveGeniusDevice(geniusDevice);
		}
	}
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
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-full min-w-fit max-w-md flex-col justify-between overflow-y-auto overscroll-contain p-4 shadow-lg *:shrink-0 md:w-[28rem]"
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
					handleSave();
				}}
				novalidate
			>
				{#if isAutoDetected}
					<div class="alert alert-info alert-soft gap-2 mb-2 p-3">
						<InfoCircle class="h-5 w-5 shrink-0 self-start mt-0.5" />
						<span class="text-sm"
							>Some fields were detected via {registrationLabel} and cannot be changed.</span
						>
					</div>
				{/if}
				<span class="inline-flex items-center">
					<IconSmokeDetector class="mr-2 h-6 w-6" />
					<span class="text-xl font-semibold">Smoke Detector</span>
				</span>

				<div class="flex flex-col lg:flex-row lg:gap-4">
					<div class="flex-1">
						<label class="label" for="smokeDetectorModel">Model</label>
						<select
							class="select select-bordered w-full pl-3"
							id="smokeDetectorModel"
							disabled={isAcoustic}
							bind:value={geniusDevice.smokeDetector.model}
						>
							{#each smokeDetectorModels as model}
								<option value={model.id}>
									{model.text}
								</option>
							{/each}
						</select>
					</div>

					<div class="flex-1">
						<label class="label" for="smokeDetectorProductionDate">Production Date</label>
						{#if geniusDevice.smokeDetector.productionDate}
							<DateInput
								bind:date={geniusDevice.smokeDetector.productionDate}
								id="smokeDetectorProductionDate"
								disabled={isAutoDetected}
							/>
							<FieldError show={productionDateError} message="Please set a valid date." />
						{:else}
							<input
								id="smokeDetectorProductionDate"
								class="input input-bordered"
								value="Unknown"
								disabled
							/>
						{/if}
					</div>

					<div class="flex-1">
						<label class="label" for="smokeDetectorSN">Serial Number</label>
						<label
							for="smokeDetectorSN"
							class="input input-bordered w-full {smokeDetectorSNRangeError || smokeDetectorSNDuplicateError ? 'border-error border-2' : ''}"
						>
							<input
								type="number"
								min={minSN}
								max={maxSN}
								disabled={isAutoDetected}
								class=""
								bind:value={geniusDevice.smokeDetector.sn}
								id="smokeDetectorSN"
							/>
						</label>
						<FieldError show={smokeDetectorSNRangeError} message="The serial number must be a valid number between {minSN} and {maxSN}." />
						<FieldError show={smokeDetectorSNDuplicateError} message="This smoke detector serial number is already used by another device." />
						{#if !isAutoDetected}
							<div class="alert mt-1 gap-2 p-2">
								<IconExclamationCircle class="h-5 w-5 shrink-0 mt-0.5" />
								<span class="text-sm">Make sure the serial number is correct.</span>
							</div>
						{/if}
					</div>
				</div>

				<div class="divider my-2"></div>

				<span class="inline-flex items-center">
					<IconRadioModule class="mr-2 h-6 w-6" />
					<span class="text-xl font-semibold">Radio Module</span>
				</span>

				<div class="flex flex-col lg:flex-row lg:gap-4">
					<div class="flex-1">
						<label class="label" for="radioModuleModel">Model</label>
						<select
							class="select select-bordered w-full pl-3"
							id="radioModuleModel"
							disabled={isAcoustic}
							bind:value={geniusDevice.radioModule.model}
						>
							{#each radioModuleModels as model}
								<option value={model.id}>
									{model.text}
								</option>
							{/each}
						</select>
					</div>

					{#if geniusDevice.radioModule.model !== GeniusRadioModule.None}
						<div class="flex-1" transition:slide|local={{ duration: 300, easing: cubicOut }}>
							<label class="label" for="radioModuleSN">Serial Number</label>
							<label
								for="radioModuleSN"
								class="input input-bordered w-full {radioModuleSNRangeError || radioModuleSNDuplicateError ? 'border-error border-2' : ''}"
							>
								<input
									type="number"
									min={minSN}
									max={maxSN}
									disabled={isAutoDetected}
									class=""
									bind:value={geniusDevice.radioModule.sn}
									id="radioModuleSN"
								/>
							</label>
							<FieldError show={radioModuleSNRangeError} message="The serial number must be a valid number between {minSN} and {maxSN}." />
							<FieldError show={radioModuleSNDuplicateError} message="This radio module serial number is already used by another device." />
						</div>
					{/if}
				</div>

				{#if isOldModule}
					<div transition:slide|local={{ duration: 300, easing: cubicOut }}>
						{#if lineFromPacket}
							<div class="alert alert-info alert-soft mt-2 gap-2 p-2">
								<InfoCircle class="h-5 w-5 shrink-0 mt-0.5" />
								<span class="text-sm"
									>The rotary position was taken from a radio packet of this module.</span
								>
							</div>
						{:else}
							<div class="alert alert-warning mt-2 gap-2 p-2">
								<IconWarning class="h-5 w-5 shrink-0 mt-0.5" />
								<span class="text-sm"
									>An acoustic readout of this radio module does not report its rotary position.
									You can set it to match the rotary switches (letter + digit) on the module, or
									leave it open: the gateway takes it from the next radio packet of the module,
									and corrects an entry that does not match.</span
								>
							</div>
						{/if}
						<div class="flex flex-col lg:flex-row lg:gap-4 mt-2">
							<div class="flex-1">
								<label class="label" for="lineMajor">Rotary Switch (major)</label>
								<select class="select select-bordered w-full pl-3" id="lineMajor" bind:value={lineMajor}>
									<option value={LINE_NOT_KNOWN}>Not known</option>
									{#each LINE_MAJORS as m}
										<option value={m} disabled={m === 'H' && !isHMajorAllowed(geniusDevice.radioModule.model)}
											>{m}</option
										>
									{/each}
								</select>
							</div>
							<div class="flex-1">
								<label class="label" for="lineMinor">Rotary Switch (minor)</label>
								<select
									class="select select-bordered w-full pl-3"
									id="lineMinor"
									bind:value={lineMinor}
									disabled={!lineKnown}
								>
									{#each availableLineMinors as n}
										<option value={n}>{n}</option>
									{/each}
								</select>
							</div>
						</div>
						<FieldError show={!!lineError} message={lineError ?? ''} />
						{#if geniusDevice.radioModule.model === GeniusRadioModule.FmBasis}
							<div class="mt-1 text-sm text-base-content/60">
								FM.Basis cannot use Sammelalarm (H) lines.
							</div>
						{/if}
					</div>
				{/if}

				<div class="divider my-2"></div>

				<span class="inline-flex items-center">
					<IconMapPin class="mr-2 h-6 w-6" />
					<span class="text-xl font-semibold">Location</span>
				</span>

				<div>
					<label class="label" for="location">Mounting location (e.g. Living room)</label>
					<input
						type="text"
						minlength={minLocationLength}
						maxlength={maxLocationLength}
						class="input input-bordered invalid:border-error w-full invalid:border-2"
						bind:value={geniusDevice.location}
						id="location"
					/>
					<FieldError show={locationError} message="Please set a location of length between {minLocationLength} and {maxLocationLength} characters." />
					{#if locationRenamesEntities}
						<!-- w-0 + min-w-full: fill the dialog without widening it. The dialog sizes
						     itself to its content (min-w-fit), so a long line would stretch it. -->
						<div class="w-0 min-w-full" transition:slide|local={{ duration: 300, easing: cubicOut }}>
							<div class="alert alert-warning mt-2 items-start gap-2 p-2">
								<IconWarning class="h-5 w-5 shrink-0 mt-0.5" />
								<span class="text-sm"
									>Saving renames this detector's entities in Home Assistant. Automations,
									scripts and dashboards that use the old entity IDs must be updated.</span
								>
							</div>
						</div>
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
						<Cancel class="h-5 w-5" />
						<span>Cancel</span>
					</button>
					<button
						class="btn btn-primary text-primary-content inline-flex items-center"
						type="submit"
						disabled={hasErrors}
					>
						<Save class="h-5 w-5" />
						<span>{saveButtonLabel}</span>
					</button>
				</div>
			</form>
		</div>
	</div>
{/if}
