<script lang="ts">
	import { modals, type ModalProps } from 'svelte-modals';
	import { fly } from 'svelte/transition';
	import { page } from '$app/state';
	import { notifications } from '$lib/components/toasts/notifications';
	import type { GeniusDevice } from '$lib/types/models';
	import {
		GeniusSmokeDetector,
		GeniusRadioModule,
		GeniusDeviceRegistration
	} from '$lib/types/enums';
	import { isStaleReadout } from '$lib/utils/deviceStatus';
	import { geniusDevices } from '$lib/stores/geniusDevices.svelte';
	import { deviceRuntime } from '$lib/stores/deviceRuntime.svelte';
	import { RADIO_STATE, RADIO_SWITCH, RADIO_FAULT_MASK } from '$lib/audio/radio-flags';
	import {
		STATUS_BATTERY_LOW,
		STATUS_DEVICE_FAULT,
		STATUS_RADIO_FAULT,
		STATUS_DISMOUNTED,
		STATUS_REPORTED_MISSING,
		flagState,
		activeStatusFlags,
		EVENT_READOUT,
		statusFlagLabels
	} from '$lib/genius/status';
	import { isOldFmModule } from '$lib/genius/line';
	import { formatDate, formatDateTime, formatAge } from '$lib/utils/formatDate';
	import DetailRow from './DetailRow.svelte';
	import Cancel from '~icons/tabler/x';
	import Edit from '~icons/tabler/pencil';
	import IconListDetails from '~icons/tabler/list-details';
	import Microphone from '~icons/tabler/microphone';
	import MicrophoneOff from '~icons/tabler/microphone-off';
	import CalendarExclamation from '~icons/tabler/calendar-exclamation';
	import Award from '~icons/tabler/award';
	import IconSmokeDetector from '~icons/custom-icons/smoke-detector-m';
	import IconRadioModule from '~icons/custom-icons/radio-module';
	import IconMapPin from '~icons/tabler/map-pin';
	import IconNumber from '~icons/tabler/number';
	import IconFactory from '~icons/tabler/building-factory-2';
	import IconCheckCircle from '~icons/tabler/circle-check';
	import IconCheck from '~icons/tabler/check';
	import IconError from '~icons/tabler/circle-x';
	import IconWarning from '~icons/tabler/alert-triangle';
	import IconInfo from '~icons/tabler/info-circle';
	import IconBattery from '~icons/tabler/battery';
	import IconBatteryOff from '~icons/tabler/battery-off';
	import IconAlarm from '~icons/tabler/bell-ringing';
	import IconShield from '~icons/tabler/shield-check';
	import IconShieldOff from '~icons/tabler/shield-off';
	import IconClock from '~icons/tabler/clock';
	import IconCake from '~icons/tabler/cake';
	import IconSignal from '~icons/tabler/antenna-bars-5';
	import IconHash from '~icons/tabler/hash';
	import IconLetterCase from '~icons/tabler/letter-case';
	import IconForms from '~icons/tabler/forms';
	import IconAccessPoint from '~icons/tabler/access-point';
	import IconShieldX from '~icons/tabler/shield-x';
	import IconRadar from '~icons/tabler/radar-2';
	import IconRefresh from '~icons/tabler/refresh';
	import IconPackages from '~icons/tabler/packages';
	import IconGauge from '~icons/tabler/gauge';
	import IconToggleRightFilled from '~icons/tabler/toggle-right-filled';
	import IconLink from '~icons/tabler/link';
	import IconLinkOff from '~icons/tabler/link-off';
	import IconUnknown from '~icons/tabler/help-circle';
	import IconReportedMissing from '~icons/tabler/antenna-off';
	import IconRestore from '~icons/tabler/restore';

	interface Props extends ModalProps {
		title: string;
		device: GeniusDevice;
		onReadout?: () => void;
		onSetLine?: () => void;
		/** Switch from this read-only view to the edit dialog. When set, the footer shows an
		 *  "Edit" button. Passed where no edit action is at hand otherwise (Overview). */
		onEdit?: () => void;
		onResetStatus?: () => void;
	}

	let {
		isOpen,
		title,
		device: openedDevice,
		onReadout,
		onSetLine,
		onEdit,
		onResetStatus
	}: Props = $props();

	// Show the device as the list has it now: a status change that arrives while the dialog is
	// open reloads the list, and the dialog follows. The prop is the fallback (e.g. a device
	// that is not part of the list).
	let device = $derived(geniusDevices.devices.find((d) => d.id === openedDevice.id) ?? openedDevice);

	// Heard over the air since the gateway started (RAM only). Kept for FM Pro X modules: they
	// send a daily supervision series, so only there "last seen" says something.
	let supervised = $derived(device.radioModule.model === GeniusRadioModule.FmProX);
	let runtime = $derived(deviceRuntime.byId[device.id]);

	const titleId = `device-details-title-${Math.random().toString(36).slice(2)}`;

	let isSecureContext = $derived(page.url.protocol === 'https:');
	let staleReadout = $derived(isStaleReadout(device));

	// Old FM modules (FM.Basis / FM.Pro) transmit only type + serial over SmartSonic;
	// radio status, DIP switches and interference are not available. The rotary position comes
	// from a radio packet of the module or is entered by hand - until then the line is required.
	let isOldModule = $derived(isOldFmModule(device.radioModule.model));
	let lineRequired = $derived(isOldModule && !device.radioModule.lineCharacter);

	const smokeDetectorModelName: Record<number, string> = {
		[GeniusSmokeDetector.Unknown]: 'Unknown',
		[GeniusSmokeDetector.GeniusH]: 'Genius H',
		[GeniusSmokeDetector.GeniusHx]: 'Genius Hx',
		[GeniusSmokeDetector.GeniusPlus]: 'Genius Plus',
		[GeniusSmokeDetector.GeniusPlusX]: 'Genius Plus X'
	};

	const radioModuleModelName: Record<number, string> = {
		[GeniusRadioModule.Unknown]: 'Unknown',
		[GeniusRadioModule.None]: 'None',
		[GeniusRadioModule.FmBasis]: 'FM.Basis',
		[GeniusRadioModule.FmPro]: 'FM.Pro',
		[GeniusRadioModule.FmMcp]: 'FM.MCP',
		[GeniusRadioModule.FmBasisX]: 'FM.Basis X',
		[GeniusRadioModule.FmProX]: 'FM.Pro X'
	};

	const registrationName: Record<number, string> = {
		[GeniusDeviceRegistration.BuiltIn]: 'Built-in',
		[GeniusDeviceRegistration.GeniusPacket]: 'Genius Packet',
		[GeniusDeviceRegistration.Manual]: 'Manual',
		[GeniusDeviceRegistration.Acoustic]: 'Acoustic'
	};

	const WARRANTY_FLAG_NAMES: string[] = [
		'Max contamination',
		'Temperature out of range',
		'Detector too old',
		'Storage time exceeded',
		'Activation time exceeded',
		'Too many events',
		'Too many alarms',
		'Too many faults',
		'Too many self-tests',
		'Too many radio faults',
		'Too many radio outages',
		'Radio installation too old',
		'Too much radio activity',
		'Too much radio interference',
		'Too many TX events',
		'Too many RX events'
	];

	// Bit masks: see $lib/audio/radio-flags. The order here is the display order.
	const RADIO_STATE_FLAGS: {
		mask: number;
		name: string;
		inactive: [string, string, string];
		neutral: boolean;
		warn?: boolean;
	}[] = [
		{
			mask: RADIO_STATE.FmFault,
			name: 'FM Fault',
			inactive: ['No ', 'FM Fault', ''],
			neutral: false
		},
		{
			mask: RADIO_STATE.TransmissionRangeTest,
			name: 'Range Test active',
			inactive: ['', 'Range Test', ' is not active'],
			neutral: true
		},
		{
			mask: RADIO_STATE.Selftest,
			name: 'Self-Test active',
			inactive: ['', 'Self-Test', ' is not active'],
			neutral: true
		},
		{
			mask: RADIO_STATE.FmBatteryLowFault,
			name: 'FM Battery Low',
			inactive: ['', 'FM Battery', ' is not low'],
			neutral: false
		},
		{
			mask: RADIO_STATE.RemoteBattLow,
			name: 'Remote Battery Low',
			inactive: ['', 'Remote Battery', ' is not low'],
			neutral: false,
			warn: true
		},
		{
			mask: RADIO_STATE.RemoteError,
			name: 'Remote Error',
			inactive: ['No ', 'Remote Error', ''],
			neutral: false,
			warn: true
		},
		{
			mask: RADIO_STATE.RadioLinkError,
			name: 'Radio Link Error',
			inactive: ['No ', 'Radio Link Error', ''],
			neutral: false
		},
		{
			mask: RADIO_STATE.RemoteAlarm,
			name: 'Remote Alarm',
			inactive: ['', 'Remote Alarm', ' is not active'],
			neutral: true
		}
	];

	const RADIO_SWITCH_CONFIG: [number, string][] = [
		[RADIO_SWITCH.SuppressWarnings, 'Suppress Warnings'],
		[RADIO_SWITCH.SuppressAlarms, 'Suppress Alarms'],
		[RADIO_SWITCH.SendCollectiveAlarm, 'Send Collective Alarm'],
		[RADIO_SWITCH.ReceiveCollectiveAlarm, 'Receive Collective Alarm'],
		[RADIO_SWITCH.RadioLinkSupervision, 'Radio Link Supervision'],
		[RADIO_SWITCH.ReducedTransmittingPower, 'Reduced TX Power']
	];

	let warrantyFlags = $derived(
		WARRANTY_FLAG_NAMES.map((name, i) => ({
			name,
			active: !!(((device.smokeDetector.warrantyFlags ?? 0) >> i) & 1)
		}))
	);

	let switchStates = $derived(
		RADIO_SWITCH_CONFIG.map(([mask, name]) => ({
			name,
			active: !!((device.radioModule.radioSwitchMask ?? 0) & mask)
		}))
	);

	// Current status: status flags received over the air, taken over from the last readout or
	// reset manually - whichever is newest. A flag the gateway never heard about stays "Unknown".
	// "Reported missing" says that a report is pending. When it is over, the radio link is not
	// thereby known to be OK, so its row is shown only while it is active.
	const STATUS_ROWS = [
		{ bit: STATUS_BATTERY_LOW, label: 'Battery', activeText: 'Low', icon: IconBattery, activeIcon: IconBatteryOff },
		{ bit: STATUS_DEVICE_FAULT, label: 'Detector', activeText: 'Fault', icon: IconSmokeDetector, activeIcon: IconSmokeDetector },
		{ bit: STATUS_RADIO_FAULT, label: 'Radio Link', activeText: 'Fault', icon: IconRadioModule, activeIcon: IconRadioModule },
		{ bit: STATUS_REPORTED_MISSING, label: 'Radio Module', activeText: 'Reported missing', icon: IconReportedMissing, activeIcon: IconReportedMissing, activeOnly: true },
		{ bit: STATUS_DISMOUNTED, label: 'Mounting', activeText: 'Dismounted', icon: IconLink, activeIcon: IconLinkOff }
	];
	const STATUS_ROW_MASK = STATUS_ROWS.reduce((acc, r) => acc | r.bit, 0);

	let activeFlags = $derived(activeStatusFlags(device));
	/** Since when and from which source a flag has its state, e.g. "since 11/21/2026, radio". */
	function stateOrigin(bit: number): string {
		const state = device.status?.find((s) => s.flag === bit);
		if (!state) return '';
		const source = state.source === EVENT_READOUT ? 'readout' : 'radio';
		return state.since ? `since ${formatDate(state.since)}, ${source}` : source;
	}
	// Active flags without a row of their own: "Fault muted" and flags not known yet
	let otherActiveFlags = $derived(statusFlagLabels(activeFlags & ~STATUS_ROW_MASK));

	function handleReadout() {
		if (!isSecureContext) {
			notifications.error('Acoustic device readout requires a secure (HTTPS) connection.', 5000);
			return;
		}
		if (onReadout) {
			modals.close();
			onReadout();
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
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-full w-full max-w-lg flex-col justify-between p-4 shadow-lg"
		>
			<div class="flex items-center justify-between">
				<h2 id={titleId} class="text-base-content flex items-center gap-2 text-2xl font-bold">
					<IconListDetails class="text-primary h-7 w-7 flex-shrink-0" />{title}
				</h2>
				<button
					class="btn btn-ghost btn-circle btn-sm"
					aria-label="Close"
					onclick={() => modals.close()}
				>
					<Cancel class="h-5 w-5" />
				</button>
			</div>

			<div class="divider my-2 shrink-0"></div>

			<div class="max-h-[70vh] min-h-0 overflow-y-auto overscroll-contain space-y-4 pr-1">
				<!-- General -->
				<div>
					<span class="block bg-base-200 px-2 py-1 rounded-sm text-base font-semibold">General</span
					>
					<div class="mt-1 space-y-1 text-sm pl-2">
						<DetailRow icon={IconMapPin} label="Location" value={device.location} />

						<DetailRow icon={IconRadar} label="Registration">
							{#if device.registration === GeniusDeviceRegistration.Manual}
								<span class="inline-flex items-center gap-1">
									<IconForms class="h-4 w-4" /><span class="font-medium">Manual</span>
								</span>
							{:else if device.registration === GeniusDeviceRegistration.GeniusPacket}
								<span class="inline-flex items-center gap-1">
									<IconAccessPoint class="h-4 w-4" /><span class="font-medium">Genius Packet</span>
								</span>
							{:else if device.registration === GeniusDeviceRegistration.Acoustic}
								<span class="inline-flex items-center gap-1">
									<Microphone class="h-4 w-4" /><span class="font-medium">Acoustic</span>
								</span>
							{:else}
								<span class="inline-flex items-center gap-1">
									<Cancel class="h-4 w-4 text-error" />
									<span class="font-medium italic text-base-content/70"
										>{registrationName[device.registration] ?? 'Unknown'}</span
									>
								</span>
							{/if}
						</DetailRow>

						<DetailRow icon={IconClock} label="Last Readout">
							{#if !device.readoutTime}
								<span class="inline-flex items-center gap-1">
									<MicrophoneOff class="h-4 w-4 text-error" />
									<span class="font-medium text-error">Never</span>
								</span>
							{:else if staleReadout}
								<span class="inline-flex items-center gap-1">
									<CalendarExclamation class="h-4 w-4 text-error" />
									<span class="font-medium text-error">{formatDateTime(device.readoutTime)}</span>
									<span class="text-base-content/50">({formatAge(device.readoutTime)} ago)</span>
								</span>
							{:else}
								<span class="inline-flex items-center gap-1">
									<Award class="h-4 w-4 text-success" />
									<span class="font-medium">{formatDateTime(device.readoutTime)}</span>
									<span class="text-base-content/50">({formatAge(device.readoutTime)} ago)</span>
								</span>
							{/if}
						</DetailRow>
					</div>
				</div>

				<!-- Current Status -->
				<div>
					<span class="block bg-base-200 px-2 py-1 rounded-sm text-base font-semibold"
						>Current Status</span
					>
					<div class="mt-1 space-y-1 text-sm pl-2">
						{#each STATUS_ROWS as row}
							{@const state = flagState(device, row.bit)}
							{@const origin = stateOrigin(row.bit)}
							{#if !row.activeOnly || state === 'active'}
								<DetailRow icon={state === 'active' ? row.activeIcon : row.icon} label={row.label}>
									{#if state === 'active'}
										<span class="inline-flex items-center gap-1">
											<IconError class="h-4 w-4 flex-shrink-0 text-error" />
											<span class="font-medium text-error">{row.activeText}</span>
											{#if origin}<span class="text-base-content/50">({origin})</span>{/if}
										</span>
									{:else if state === 'ok'}
										<span class="inline-flex items-center gap-1">
											<IconCheckCircle class="h-4 w-4 flex-shrink-0 text-success" />
											<span class="font-medium">OK</span>
											{#if origin}<span class="text-base-content/50">({origin})</span>{/if}
										</span>
									{:else}
										<span class="inline-flex items-center gap-1">
											<IconUnknown class="h-4 w-4 flex-shrink-0 text-base-content/40" />
											<span class="italic text-base-content/50">Unknown</span>
										</span>
									{/if}
								</DetailRow>
							{/if}
						{/each}

						{#each otherActiveFlags as flag}
							<DetailRow icon={IconInfo} label="Flag">
								<span class="font-medium">{flag}</span>
							</DetailRow>
						{/each}

						{#if activeFlags !== 0 && onResetStatus}
							<div class="flex justify-end pt-1">
								<button
									class="btn btn-sm btn-warning inline-flex items-center"
									type="button"
									onclick={() => onResetStatus?.()}
								>
									<IconRestore class="h-4 w-4" />
									<span>Reset Status</span>
								</button>
							</div>
						{/if}
					</div>
				</div>

				<!-- Smoke Detector -->
				<div>
					<span class="block bg-base-200 px-2 py-1 rounded-sm text-base font-semibold"
						>Smoke Detector</span
					>
					<div class="mt-1 space-y-1 text-sm pl-2">
						<DetailRow
							icon={IconSmokeDetector}
							label="Model"
							value={smokeDetectorModelName[device.smokeDetector.model ?? -1] ?? 'Unknown'}
						/>
						<DetailRow icon={IconNumber} label="Serial Number" value={device.smokeDetector.sn} />
						<DetailRow
							icon={IconFactory}
							label="Production Date"
							value={formatDate(device.smokeDetector.productionDate)}
						/>
						<DetailRow
							icon={IconCake}
							label="Age"
							value={formatAge(device.smokeDetector.productionDate)}
						/>

						{#if device.readoutTime}
							<!-- Findings of the last acoustic readout that have no status flag. Battery, detector
							     fault and radio link are part of the Current Status above. -->
							<div class="divider my-1 mt-3 text-sm text-base-content/40">Readout Findings</div>

							<DetailRow
								icon={device.smokeDetector.dirtForecastNegative ? IconShieldOff : IconShield}
								label="Dirt Forecast"
							>
								{#if device.smokeDetector.dirtForecastNegative}
									<span class="inline-flex items-center gap-1">
										<IconError class="h-4 w-4 flex-shrink-0 text-error" />
										<span class="font-medium text-error">Negative</span>
									</span>
								{:else}
									<span class="inline-flex items-center gap-1">
										<IconCheckCircle class="h-4 w-4 flex-shrink-0 text-success" />
										<span class="font-medium">OK</span>
									</span>
								{/if}
							</DetailRow>

							<DetailRow
								icon={IconGauge}
								label="Chamber Drift"
								value={device.smokeDetector.driftState ?? 0}
							/>

							<DetailRow
								icon={(device.smokeDetector.warrantyFlags ?? 0) > 0 ? IconShieldX : IconShield}
								label="Warranty"
							>
								{#if (device.smokeDetector.warrantyFlags ?? 0) > 0}
									<span class="inline-flex items-center gap-1">
										<IconError class="h-4 w-4 flex-shrink-0 text-error" />
										<span class="font-medium text-error">Voided</span>
									</span>
								{:else}
									<span class="inline-flex items-center gap-1">
										<IconCheckCircle class="h-4 w-4 flex-shrink-0 text-success" />
										<span class="font-medium">OK</span>
									</span>
								{/if}
							</DetailRow>

							{#each warrantyFlags as { name, active }}
								<div class="flex items-center gap-2 pl-8">
									{#if active}
										<IconError class="h-3.5 w-3.5 flex-shrink-0 text-error" />
										<span class="text-xs text-error">{name}</span>
									{:else}
										<IconCheck class="h-3.5 w-3.5 flex-shrink-0 text-success" />
										<span class="text-xs text-base-content/40"><em>{name}</em> not set</span>
									{/if}
								</div>
							{/each}

							<div class="divider my-1 mt-3 text-sm text-base-content/40">Statistics</div>

							<DetailRow
								icon={IconClock}
								label="Last Self-Test"
								value={formatDate(device.smokeDetector.lastSelftest)}
							/>
							<DetailRow
								icon={IconAlarm}
								label="Last Alarm"
								value={formatDate(device.smokeDetector.lastAlarm)}
							/>
							<DetailRow
								icon={IconAlarm}
								label="Alarms (total)"
								value={device.smokeDetector.alarmCountTotal ?? 0}
							/>
							<DetailRow
								icon={IconAlarm}
								label="Alarms (3 months)"
								value={device.smokeDetector.alarmCountLast3Months ?? 0}
							/>
							<DetailRow
								icon={IconRefresh}
								label="Deinstallations"
								value={device.smokeDetector.deinstallationCount ?? 0}
							/>
							<DetailRow
								icon={IconPackages}
								label="Storage Hours"
								value={device.smokeDetector.hoursInStorageMode ?? 0}
							/>
						{/if}
					</div>
				</div>

				<!-- Radio Module -->
				<div>
					<span class="block bg-base-200 px-2 py-1 rounded-sm text-base font-semibold"
						>Radio Module</span
					>
					{#if device.radioModule.model === GeniusRadioModule.None || device.radioModule.model == null}
						<p class="mt-1 text-sm italic text-base-content/60">No radio module installed.</p>
					{:else}
						<div class="mt-1 space-y-1 text-sm pl-2">
							<DetailRow
								icon={IconRadioModule}
								label="Model"
								value={radioModuleModelName[device.radioModule.model ?? -1] ?? 'Unknown'}
							/>
							<DetailRow icon={IconNumber} label="Serial Number" value={device.radioModule.sn} />

							{#if supervised}
								<DetailRow icon={IconClock} label="Last Seen">
									{#if runtime}
										<span class="font-medium">{formatDateTime(runtime.lastSeen)}</span>
									{:else}
										<span class="italic text-base-content/50"
											>Not heard since the gateway started</span
										>
									{/if}
								</DetailRow>
								{#if runtime?.rssi !== undefined}
									<DetailRow icon={IconSignal} label="Signal">
										<span class="font-medium">{runtime.rssi} dBm</span>
										<span class="text-base-content/50">({formatDateTime(runtime.rssiTime)})</span>
									</DetailRow>
								{/if}
							{/if}

							{#snippet alarmLineRows()}
								{#if device.radioModule.lineId}
									<DetailRow icon={IconHash} label="Line ID" value={device.radioModule.lineId} />
								{/if}
								{#if lineRequired}
									<DetailRow icon={IconToggleRightFilled} label="Rotary Switch">
										{#if onSetLine}
											<button
												class="btn btn-sm btn-warning inline-flex items-center"
												type="button"
												onclick={() => {
													modals.close();
													onSetLine?.();
												}}
											>
												<IconForms class="h-4 w-4" />
												<span>Set Alarm Line manually</span>
											</button>
										{/if}
									</DetailRow>
								{:else if device.radioModule.lineManual || isOldModule}
									<DetailRow
										icon={IconToggleRightFilled}
										label="Rotary Switches"
										value={`${device.radioModule.lineCharacter ?? '?'}.${device.radioModule.lineNumber ?? '?'}`}
									/>
								{:else if device.radioModule.lineCharacter || device.radioModule.lineNumber != null}
									<DetailRow
										icon={IconLetterCase}
										label="Line"
										value={`${device.radioModule.lineCharacter ?? '?'}.${device.radioModule.lineNumber ?? '?'}`}
									/>
								{/if}
							{/snippet}

							{#if isOldModule}
								<!-- Old FM modules expose only type + serial. Radio status, DIP and
								     interference are unavailable; alarm line ID and rotary position are learned
								     from the radio packets of the module, the rotary position can be entered by hand. -->
								<div class="divider my-1 mt-3 text-sm text-base-content/40">Alarm Line</div>
								{@render alarmLineRows()}
								<div class="alert alert-info alert-soft mt-3 gap-2 p-3">
									<IconInfo class="mt-0.5 h-5 w-5 shrink-0 self-start" />
									<span class="text-sm">
										FM.Basis / FM.Pro transmit only type and serial number - radio status, DIP
										switches and interference are not available via acoustic readout. The gateway
										takes the alarm line ID and the rotary position from the radio packets of the
										module - an alarm, a status change or a line test.
										{#if !device.radioModule.lineId || !device.radioModule.lineCharacter}
											What is still missing comes with the next such packet.
										{/if}
										{#if device.radioModule.lineManual}
											The rotary position was entered by hand; a packet of the module replaces it
											if the module is set differently.
										{/if}
									</span>
								</div>
							{:else if device.readoutTime}
								<!-- What the radio module reported in the last readout. The current state of the
								     radio link is part of the Current Status above. -->
								<div class="divider my-1 mt-3 text-sm text-base-content/40">Readout Findings</div>

								<!-- Matches Hekatron Genius Home: FmFault or FmBatteryLowFault -->
								{@const fmFault = !!((device.radioModule.radioStateMask ?? 0) & RADIO_FAULT_MASK)}
								<DetailRow icon={IconCheckCircle} label="Radio Module">
									{#if fmFault}
										<span class="inline-flex items-center gap-1">
											<IconError class="h-4 w-4 flex-shrink-0 text-error" />
											<span class="font-medium text-error">Fault</span>
										</span>
									{:else}
										<span class="inline-flex items-center gap-1">
											<IconCheckCircle class="h-4 w-4 flex-shrink-0 text-success" />
											<span class="font-medium">OK</span>
										</span>
									{/if}
								</DetailRow>

								<DetailRow icon={IconRadar} label="Radio State Flags" />

								{#each RADIO_STATE_FLAGS as flag}
									{@const active = !!((device.radioModule.radioStateMask ?? 0) & flag.mask)}
									<div class="flex items-center gap-2 pl-6">
										{#if active && flag.warn}
											<IconWarning class="h-3.5 w-3.5 flex-shrink-0 text-warning" />
											<span class="text-xs text-warning">{flag.name}</span>
										{:else if active}
											<IconError class="h-3.5 w-3.5 flex-shrink-0 text-error" />
											<span class="text-xs text-error">{flag.name}</span>
										{:else if flag.neutral}
											<Cancel class="h-3.5 w-3.5 flex-shrink-0 text-base-content/30" />
											<span class="text-xs text-base-content/40"
												>{flag.inactive[0]}<em>{flag.inactive[1]}</em>{flag.inactive[2]}</span
											>
										{:else}
											<IconCheck class="h-3.5 w-3.5 flex-shrink-0 text-success" />
											<span class="text-xs text-base-content/40"
												>{flag.inactive[0]}<em>{flag.inactive[1]}</em>{flag.inactive[2]}</span
											>
										{/if}
									</div>
								{/each}

								{#if (device.radioModule.radioInterference ?? 0) > 0}
									<DetailRow
										icon={IconSignal}
										label="Interference"
										value={`${device.radioModule.radioInterference}%`}
									/>
								{/if}

								<div class="divider my-1 mt-3 text-sm text-base-content/40">Alarm Line</div>

								{@render alarmLineRows()}

								<DetailRow icon={IconToggleRightFilled} label="DIP Switch Config" />

								{#each switchStates as { name, active }}
									<div class="flex items-center gap-2 pl-6">
										{#if active}
											<IconCheck class="h-3.5 w-3.5 flex-shrink-0 text-success" />
											<span class="text-xs"><em>{name}</em> is on</span>
										{:else}
											<Cancel class="h-3.5 w-3.5 flex-shrink-0 text-base-content/30" />
											<span class="text-xs text-base-content/40"><em>{name}</em> is off</span>
										{/if}
									</div>
								{/each}
							{/if}
						</div>
					{/if}
				</div>
			</div>

			<!-- Footer -->
			<div class="divider my-2 shrink-0"></div>
			<div class="flex justify-end gap-2">
				<button class="btn btn-neutral text-neutral-content btn-sm" onclick={() => modals.close()}>
					<Cancel class="h-5 w-5" />
					Close
				</button>
				{#if onEdit}
					<button
						class="btn btn-primary text-primary-content btn-sm"
						onclick={() => {
							modals.close();
							onEdit?.();
						}}
					>
						<Edit class="h-5 w-5" />
						Edit
					</button>
				{/if}
				{#if onReadout}
					<button
						class={isSecureContext
							? 'btn btn-primary text-primary-content btn-sm'
							: 'btn btn-warning text-warning-content btn-sm'}
						onclick={handleReadout}
					>
						<span class="relative inline-flex">
							<Microphone class="h-5 w-5" />
							{#if !isSecureContext}
								<Cancel class="absolute -bottom-1 -right-1.5 h-3.5 w-3.5" />
							{/if}
						</span>
						Update
					</button>
				{/if}
			</div>
		</div>
	</div>
{/if}
