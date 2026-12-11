<script lang="ts">
	import { onMount } from 'svelte';
	import type { PageData } from './$types';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { modals } from 'svelte-modals';
	import { slide } from 'svelte/transition';
	import { cubicOut } from 'svelte/easing';
	import { user } from '$lib/stores/user';
	import { notifications } from '$lib/components/toasts/notifications';
	import type {
		GeniusDevices,
		GeniusDevice,
		GeniusAlarm,
		GeniusSmokeDetectorInfo,
		GeniusRadioModuleInfo,
		AlarmLine,
		ReportSettings,
		StaticSystemInformation,
		WifiStatus,
		ConfigCheckProbeEvent,
		ConfigCheckResponder
	} from '$lib/types/models';
	import {
		GeniusDeviceRegistration,
		AlarmLineAcquisition,
		GeniusAlarmEnding,
		GeniusRadioModule,
		GeniusSmokeDetector
	} from '$lib/types/enums';
	import type { TunerData } from '$lib/audio/tuner-pipeline';
	import { jsonDateReviver, downloadObjectAsJson } from '$lib/utils/misc';
	import {
		getDeviceFaults,
		getSmokeDetectorFaults,
		getRadioModuleFaults
	} from '$lib/utils/deviceStatus';
	import { isOldFmModule } from '$lib/genius/line';
	import { EVENT_ALARM } from '$lib/genius/status';
	import { deviceAlarms } from '$lib/genius/activity';
	import { geniusDevices } from '$lib/stores/geniusDevices.svelte';
	import { cc1101Status } from '$lib/stores/cc1101.svelte';
	import { socket } from '$lib/stores/socket';
	import { watchHaEntityRename } from '$lib/stores/haEntityRename.svelte';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import Spinner from '$lib/components/Spinner.svelte';
	import DraggableList from '$lib/components/DraggableList.svelte';
	import AlarmLineHeading from '$lib/components/genius/AlarmLineHeading.svelte';
	import { groupByAlarmLine, reorderWithinGroup } from '$lib/genius/lineGroups';
	import { lineGrouping } from '$lib/stores/lineGrouping.svelte';
	import IconGroupByLine from '~icons/tabler/folders';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import InfoDialog from '$lib/components/InfoDialog.svelte';
	import ActivityLog from './ActivityLog.svelte';
	import AcousticDetectionDialog from './AcousticDetectionDialog.svelte';
	import DeviceImportDialog from './DeviceImportDialog.svelte';
	import DeviceDetailsDialog from './DeviceDetailsDialog.svelte';
	import ProbeProgressDialog from './ProbeProgressDialog.svelte';
	import EditAlarmLine from '../alarm-lines/EditAlarmLine.svelte';
	import PdfReportDialog from './PdfReportDialog.svelte';
	import SmokeDetectorRow from './SmokeDetectorRow.svelte';
	import {
		apiPutDevice,
		afterDeviceSaved,
		isHaEnabled,
		loadHaRenameOption,
		openDeviceEditor
	} from './deviceSave.svelte';
	import { escapeHtml } from '$lib/genius/entityRename';
	import { homeAssistantCutOff, cutOffWarning, tellNotInformed } from '$lib/genius/haCutOff';
	import {
		authHeaders,
		fetchAlarmLines,
		fetchRegisteredLineIds,
		postAlarmLines
	} from './restApi';
	import { matchAcousticResult, matchAcousticUpdate } from './acousticMatch';
	import DeleteAll from '~icons/tabler/trash-x';
	import Add from '~icons/tabler/circle-plus';
	import Replace from '~icons/tabler/replace';
	import SmokeDetector from '~icons/custom-icons/smoke-detector-m';
	import Cancel from '~icons/tabler/x';
	import ClipboardList from '~icons/tabler/clipboard-list';
	import Check from '~icons/tabler/check';
	import Save from '~icons/tabler/device-floppy';
	import Load from '~icons/tabler/folder-open';
	import Microphone from '~icons/tabler/microphone';
	import BellRinging from '~icons/tabler/bell-ringing';
	import BellOff from '~icons/tabler/bell-off';
	import Radar from '~icons/tabler/radar';

	interface Props {
		data: PageData;
	}

	const GENIUS_DEVICE_DEFAULT_LOCATION = 'Unknown location';

	// Backend rejects request bodies > 16 KB (PsychicHttp MAX_REQUEST_BODY_SIZE).
	// Budget set well below the hard limit because larger chunks have been observed to
	// stall the HTTP task before our handler runs (likely body-read / JsonDocument
	// memory pressure under WS keepalive load - TBC via server-side log).
	// 6 KB ≈ 3 fully-populated devices per chunk; 50-device imports = ~17 round-trips,
	// well within an acceptable interactive latency budget.
	const IMPORT_CHUNK_BYTE_BUDGET = 6000;

	/** Version of the device file format, written by the export and expected by the import.
	 *  Must match GATEWAY_DEVICES_CONFIG_VERSION of the firmware. */
	const DEVICES_FILE_VERSION = 3;

	let { data }: Props = $props();

	$effect(() => {
		if (!$user.admin) goto('/');
	});

	/** Clear all status flags of a device (fault fixed / device replaced). The server returns the
	 *  updated device, which replaces the local store entry. */
	async function apiResetStatus(id: number): Promise<boolean> {
		try {
			const response = await fetch('/rest/gateway-devices/device/reset-status', {
				method: 'POST',
				headers: authHeaders(),
				body: JSON.stringify({ id })
			});
			if (response.status === 200) {
				const saved = JSON.parse(await response.text(), jsonDateReviver) as GeniusDevice;
				const idx = geniusDevices.devices.findIndex((d) => d.id === saved.id);
				if (idx >= 0) geniusDevices.devices[idx] = saved;
				notifications.success('Smoke detector status reset.', 3000);
				return true;
			}
			notifications.error('Resetting the smoke detector status failed.', 3000);
			return false;
		} catch (error) {
			console.error('Error:', error);
			notifications.error('Resetting the smoke detector status failed.', 3000);
			return false;
		}
	}

	/** `warned`: the user was told before that Home Assistant cannot be informed right now. */
	async function apiDeleteDevice(id: number, warned = false): Promise<boolean> {
		try {
			const response = await fetch('/rest/gateway-devices/device/delete', {
				method: 'POST',
				headers: authHeaders(),
				body: JSON.stringify({ id })
			});
			if (response.status === 200) {
				const answer = await response.json().catch(() => ({}));
				const gone = geniusDevices.devices.find((d) => d.id === id);
				geniusDevices.devices = geniusDevices.devices.filter((d) => d.id !== id);
				notifications.success('Smoke detector deleted.', 3000);
				// the MQTT connection went down between the question and the deletion
				if (answer.haInformed === false && !warned && gone) {
					tellNotInformed('smoke detector', [gone.location], geniusDevices.devices.length);
				}
				return true;
			}
			notifications.error('Deleting smoke detector failed.', 3000);
			return false;
		} catch (error) {
			console.error('Error:', error);
			notifications.error('Deleting smoke detector failed.', 3000);
			return false;
		}
	}

	async function apiReorderDevices(order: number[]): Promise<boolean> {
		try {
			const response = await fetch('/rest/gateway-devices/reorder', {
				method: 'POST',
				headers: authHeaders(),
				body: JSON.stringify({ order })
			});
			if (response.status === 200) return true;
			notifications.error('Reordering failed.', 3000);
			return false;
		} catch (error) {
			console.error('Error:', error);
			notifications.error('Reordering failed.', 3000);
			return false;
		}
	}

	/** Group devices into chunks whose serialized JSON byte size stays under the budget.
	 *  Each chunk always contains at least one device - a device larger than the budget
	 *  is sent on its own and the server may reject it (surfaced as an error). */
	function chunkByBytes(devices: GeniusDevice[]): GeniusDevice[][] {
		const encoder = new TextEncoder();
		const chunks: GeniusDevice[][] = [];
		let current: GeniusDevice[] = [];
		let currentBytes = 2; // outer "[]"
		for (const d of devices) {
			const devBytes = encoder.encode(JSON.stringify(d)).length;
			const separatorBytes = current.length > 0 ? 1 : 0; // comma between elements
			if (current.length > 0 && currentBytes + separatorBytes + devBytes > IMPORT_CHUNK_BYTE_BUDGET) {
				chunks.push(current);
				current = [];
				currentBytes = 2;
			}
			current.push(d);
			currentBytes += (current.length > 1 ? 1 : 0) + devBytes;
		}
		if (current.length > 0) chunks.push(current);
		return chunks;
	}

	/** Atomically replace the full device list using the chunked-import protocol.
	 *  Used for file import and for "delete all" - both cases where holding the whole
	 *  payload in one HTTP body would exceed the backend's body-size limit.
	 *
	 *  `onProgress` lets a progress dialog drive its UI from the chunk loop.
	 *  `signal` cancels in-flight fetches and breaks out of the chunk loop; on user
	 *  abort the function still POSTs /import/abort with an UNbound fetch so the
	 *  server-side session slot is freed even after the signal has fired. */
	async function replaceAllDevices(
		devices: GeniusDevice[],
		onProgress?: (p: import('./DeviceImportDialog.svelte').ImportProgress) => void,
		signal?: AbortSignal
	): Promise<{ ok: boolean; error?: string; aborted?: boolean; haInformed?: boolean }> {
		let sessionId = '';
		// Cleanup uses a fresh fetch (no signal) so it completes even after the caller
		// aborted the controller - otherwise we'd leave the server-side session slot held.
		const cleanupSession = async () => {
			if (!sessionId) return;
			await fetch('/rest/gateway-devices/import/abort', {
				method: 'POST',
				headers: authHeaders(),
				body: JSON.stringify({ sessionId })
			}).catch(() => {});
			sessionId = '';
		};
		const isAborted = () => signal?.aborted === true;
		try {
			onProgress?.({ phase: 'starting' });
			const beginRes = await fetch('/rest/gateway-devices/import/begin', {
				method: 'POST',
				headers: authHeaders(),
				signal
			});
			if (beginRes.status !== 200) {
				const msg = beginRes.status === 409
					? 'Another import is in progress. Please try again in a minute.'
					: 'Could not start import.';
				return { ok: false, error: msg };
			}
			sessionId = (await beginRes.json()).sessionId as string;

			const chunks = chunkByBytes(devices);
			let devicesSent = 0;
			for (let i = 0; i < chunks.length; i++) {
				if (isAborted()) {
					await cleanupSession();
					return { ok: false, aborted: true };
				}
				const chunk = chunks[i];
				const chunkRes = await fetch('/rest/gateway-devices/import/chunk', {
					method: 'POST',
					headers: authHeaders(),
					body: JSON.stringify({ sessionId, devices: chunk }),
					signal
				});
				if (chunkRes.status !== 200) {
					const detail = await chunkRes.text().catch(() => '');
					await cleanupSession();
					return {
						ok: false,
						error: `Chunk rejected (${chunkRes.status})` + (detail ? `: ${detail}` : '')
					};
				}
				devicesSent += chunk.length;
				onProgress?.({
					phase: 'uploading',
					chunkIndex: i + 1,
					totalChunks: chunks.length,
					devicesSent,
					devicesTotal: devices.length
				});
			}

			if (isAborted()) {
				await cleanupSession();
				return { ok: false, aborted: true };
			}

			onProgress?.({ phase: 'committing' });
			const commitRes = await fetch('/rest/gateway-devices/import/commit', {
				method: 'POST',
				headers: authHeaders(),
				body: JSON.stringify({ sessionId }),
				signal
			});
			if (commitRes.status !== 200) {
				await cleanupSession();
				return { ok: false, error: 'Commit failed.' };
			}
			sessionId = ''; // committed - no abort needed
			const committed = await commitRes.json().catch(() => ({}));

			// Server is now authoritative - adopt the submitted list locally.
			geniusDevices.devices = devices;
			return { ok: true, haInformed: committed.haInformed !== false };
		} catch (error) {
			// AbortController.abort() causes fetch to throw a DOMException with name 'AbortError'.
			const aborted = isAborted() || (error instanceof DOMException && error.name === 'AbortError');
			if (!aborted) console.error('Error:', error);
			await cleanupSession();
			if (aborted) return { ok: false, aborted: true };
			return { ok: false, error: error instanceof Error ? error.message : String(error) };
		}
	}

	/** Thin wrapper for callers that don't want the progress dialog (delete-all). */
	async function replaceAllDevicesQuiet(devices: GeniusDevice[]): Promise<boolean> {
		const result = await replaceAllDevices(devices);
		if (!result.ok) notifications.error(result.error ?? 'Import failed.', 4000);
		return result.ok;
	}

	async function confirmDeleteAll() {
		const count = geniusDevices.devices.length;
		const names = geniusDevices.devices.map((d) => d.location);
		// Home Assistant is told over MQTT that the detectors are gone - say so if it cannot be told now
		const cutOff = count > 0 && (await homeAssistantCutOff());
		modals.open(ConfirmDialog, {
			title: 'Delete all smoke detectors',
			message:
				`You are about to permanently delete all <strong>${count} smoke detector${count !== 1 ? 's' : ''}</strong> ` +
				`including their complete alarm history.<br><br>` +
				`<strong>This action cannot be undone.</strong> Export a backup using the save button before proceeding.` +
				(cutOff ? cutOffWarning('smoke detector', names, 0) : ''),
			labels: {
				cancel: { label: 'Cancel', icon: Cancel },
				confirm: { label: 'Delete all', icon: DeleteAll }
			},
			confirmClass: 'btn-error',
			onConfirm: async () => {
				modals.close();
				const result = await replaceAllDevices([]);
				if (!result.ok) notifications.error(result.error ?? 'Import failed.', 4000);
				else if (result.haInformed === false && !cutOff) tellNotInformed('smoke detector', names, 0);
			}
		});
	}

	async function confirmDelete(index: number) {
		const device = geniusDevices.devices[index];
		const cutOff = await homeAssistantCutOff();
		modals.open(ConfirmDialog, {
			title: 'Confirm to delete Genius device',
			message:
				'Are you sure you want to delete the Genius device "' +
				device.smokeDetector.sn +
				' (' +
				escapeHtml(device.location) +
				')"?' +
				(cutOff
					? cutOffWarning('smoke detector', [device.location], geniusDevices.devices.length - 1)
					: ''),
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Yes', icon: Check }
			},
			onConfirm: async () => {
				modals.close();
				await apiDeleteDevice(device.id, cutOff);
			}
		});
	}

	// ── Home Assistant entity-ID rename ────────────────────────────────────────
	// With the HA option "update entity IDs" on, saving a changed location makes the gateway
	// rename that detector's entities. The editor warns about it beforehand (see
	// openDeviceEditor); the gateway reports the rename itself through a WebSocket event
	// (progress dialog, or an info dialog when it had to be deferred).
	onMount(() => watchHaEntityRename());

	function handleEdit(index: number) {
		openDeviceEditor(geniusDevices.devices[index]);
	}

	function handleNewGeniusDevice() {
		openDeviceEditor(undefined, { title: 'Add smoke detector', titleIcon: Add });
	}

	// ── ConfigCheckProbe signal survey ─────────────────────────────────────────
	let probing = $state(false);

	/** Re-fetch the device list so the survey's persisted RSSI shows in the list. */
	async function refreshDevices() {
		try {
			const response = await fetch('/rest/gateway-devices', {
				method: 'GET',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
			if (response.status === 200) {
				geniusDevices.devices = (
					JSON.parse(await response.text(), jsonDateReviver) as GeniusDevices
				).devices;
			}
		} catch (error) {
			console.error('Failed to refresh devices after probe:', error);
		}
	}

	/** Trigger a ConfigCheckProbe RSSI survey (measures directly-reachable radio modules). */
	async function handleProbeSignal() {
		if (probing) return;
		probing = true;
		try {
			const response = await fetch('/rest/config-check-probe', {
				method: 'POST',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
			if (response.status !== 202) {
				probing = false;
				const body = await response.json().catch(() => ({}));
				notifications.error(body?.reason ?? 'Could not start signal probe.', 5000);
				return;
			}
			// On 202 keep the spinner until the 'done' WS event (~1 min: two 30 s listening sweeps);
			// safety net (survey window + margin) clears it if the event is missed.
			const body = await response.json().catch(() => ({}));
			const windowMs = typeof body?.windowMs === 'number' ? body.windowMs : 60000;
			const sweepId = typeof body?.sweepId === 'number' ? body.sweepId : 0;
			setTimeout(() => (probing = false), windowMs + 5000);
			// Snapshot the configured alarm lines so the dialog can offer to register lines it hasn't seen.
			const registeredLineIds = await fetchRegisteredLineIds();
			// Live progress dialog: fills in responders (known grouped first, then new nearby) as they answer.
			modals.open(ProbeProgressDialog, {
				title: 'Signal probe',
				windowMs,
				sweepId,
				registeredLineIds,
				onAdd: (r: ConfigCheckResponder, onAdded: () => void) => handleAddDiscovered(r, onAdded),
				onAddLine: (lineId: number, onRegistered: () => void) =>
					openAddAlarmLine(lineId, onRegistered),
				onStop: () => stopProbe(),
				onCancel: () => cancelProbe()
			});
		} catch {
			probing = false;
			notifications.error('Could not start signal probe.', 5000);
		}
	}

	/** Finalize a running survey early (user pressed "Stop probing"). The backend keeps + persists the
	 *  responders heard so far and emits 'done', which the WS effect below handles (clears the spinner,
	 *  refreshes the list). The dialog stays open on the results so the user can add what showed up. */
	async function stopProbe() {
		try {
			await fetch('/rest/config-check-probe/stop', {
				method: 'POST',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
		} catch {
			/* best-effort - the backend also self-terminates at the end of its window */
		}
	}

	/** Abort a running survey (dialog closed before it finished). Best-effort: clears the local
	 *  spinner immediately; the backend stops collecting and skips finalize/persist. */
	async function cancelProbe() {
		probing = false;
		try {
			await fetch('/rest/config-check-probe/cancel', {
				method: 'POST',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
		} catch {
			/* best-effort - the backend also self-terminates at the end of its window */
		}
	}

	/** Open the device editor pre-seeded with a discovered radio module's serial + RSSI.
	 *  onAdded is called once the device is saved so the probe dialog can mark its row "Added". */
	function handleAddDiscovered(r: ConfigCheckResponder, onAdded: () => void) {
		const device: GeniusDevice = {
			id: 0,
			smokeDetector: {
				model: GeniusSmokeDetector.GeniusPlusX,
				sn: 0,
				productionDate: new Date()
			} as GeniusSmokeDetectorInfo,
			radioModule: {
				model: GeniusRadioModule.FmBasisX,
				sn: r.sn,
				lineId: r.lineId,
				rssi: r.rssi,
				lastRangeTest: new Date()
			} as GeniusRadioModuleInfo,
			location: '',
			registration: GeniusDeviceRegistration.Manual,
			isAlarming: false
		};
		openDeviceEditor(device, {
			title: 'Add discovered device',
			titleIcon: Add,
			onSaved: onAdded
		});
	}

	// Subscribe to the survey progress/result event while this page is mounted. The live per-module
	// breakdown is shown by ProbeProgressDialog; here we only keep the toolbar spinner in sync and
	// refresh the list on completion so persisted RSSI lands.
	$effect(() => {
		const handler = (evt: ConfigCheckProbeEvent) => {
			if (evt.phase === 'started') {
				probing = true;
			} else if (evt.phase === 'cancelled') {
				probing = false;
				notifications.info('Signal probe cancelled', 5000);
			} else if (evt.phase === 'done') {
				probing = false;
				refreshDevices();
				const known = evt.knownUpdated ?? 0;
				const disc = evt.discovered?.length ?? 0;
				const label = evt.stopped ? 'Signal probe stopped' : 'Signal probe';
				notifications.success(
					`${label}: ${evt.responderCount ?? 0} responded, ${known} updated` +
						(disc > 0 ? `, ${disc} new nearby` : ''),
					5000
				);
			}
		};
		socket.on<ConfigCheckProbeEvent>('config-check-probe', handler);
		return () => socket.off('config-check-probe', handler);
	});

	function handleAlarmLog(index: number) {
		const device = geniusDevices.devices[index];
		modals.open(ActivityLog, {
			title: 'Activity log',
			geniusDevice: device,
			// Filtered to the alarms if the log holds any - otherwise the dialog would open empty
			alarmsOnly: deviceAlarms(device).length > 0
		});
	}

	// Grouping by alarm line. The line is a property of the radio module, so a detector cannot
	// be dragged into another group; reordering inside a group changes the one global order.
	let grouped = $derived(lineGrouping.active(geniusDevices.devices));
	let lineGroups = $derived(groupByAlarmLine(geniusDevices.devices, lineGrouping.names));
	// Groups the user folded away, by alarm line; not remembered
	let collapsedLines = $state<Record<number, boolean>>({});

	$effect(() => {
		if (geniusDevices.isLoaded) lineGrouping.loadNames();
	});

	function handleGroupReorder(reorderedGroup: GeniusDevice[]) {
		handleDeviceReorder(reorderWithinGroup(geniusDevices.devices, reorderedGroup));
	}

	function handleDeviceReorder(reorderedDevices: GeniusDevice[]) {
		const orderChanged = reorderedDevices.some(
			(d, i) => d.smokeDetector.sn !== geniusDevices.devices[i]?.smokeDetector.sn
		);
		geniusDevices.devices = reorderedDevices;
		if (orderChanged) apiReorderDevices(reorderedDevices.map((d) => d.id));
	}

	function handleAcousticDetection() {
		if (page.url.protocol !== 'https:') {
			notifications.error('Acoustic device detection requires a secure (HTTPS) connection.', 5000);
			return;
		}
		modals.open(AcousticDetectionDialog, {
			title: 'Acoustic Device Detection',
			onSuccess: (data: TunerData) => handleAcousticResult(data)
		});
	}

	function tunerDataToGeniusDevice(data: TunerData): GeniusDevice {
		const sd: GeniusSmokeDetectorInfo = {
			model: data.productType,
			sn: data.serialNumber,
			productionDate: data.productionDate,
			lastSelftest: data.lastSelftest ?? undefined,
			lastAlarm: data.lastAlarm ?? undefined,
			deinstallationCount: data.deinstallationCount,
			alarmCountTotal: data.alarmCount,
			alarmCountLast3Months: data.alarmCountLast3Months,
			hoursInStorageMode: data.hoursInStorageMode,
			warrantyFlags: data.warrantyFlagsRaw,
			batteryLowFault: data.batteryLowFault,
			deviceFault: data.deviceFault,
			driftState: data.driftState,
			dirtForecastNegative: data.dirtForecastNegative
		};
		// Old FM modules (FM.Basis / FM.Pro) transmit lineId == 0 and an unreliable
		// line byte over SmartSonic, so the readout's line fields are not used for them
		// (see lib/genius/line.ts). The alarm line ID and the rotary position come from their
		// radio packets; the rotary position can also be entered by hand.
		const oldModule = isOldFmModule(data.radioProductType);
		const rm: GeniusRadioModuleInfo = {
			model: data.radioProductType,
			sn: data.radioSerialNumber ?? 0,
			lineId: oldModule ? 0 : data.lineId,
			lineCharacter: oldModule ? undefined : data.lineCharacter,
			lineNumber: oldModule ? undefined : data.lineNumber,
			radioStateMask: data.radioStateMask,
			radioSwitchMask: data.radioSwitchMask,
			radioInterference: data.radioInterference,
			radioNetworkFault: data.radioNetworkFault
		};
		return {
			id: 0,
			smokeDetector: sd,
			radioModule: rm,
			location: GENIUS_DEVICE_DEFAULT_LOCATION,
			registration: GeniusDeviceRegistration.Acoustic,
			isAlarming: false,
			readoutTime: new Date(),
			readoutProtocolVersion: data.protocolVersion
		} as GeniusDevice;
	}

	/** Open the alarm-line editor pre-seeded with a probe-discovered line ID (default name "Line <id>"),
	 *  mirroring the device-add flow which opens the device editor. The discovered ID is locked
	 *  (acquisition = SignalProbe) so only the name is edited. Calls onRegistered after a successful
	 *  save so the caller (the probe dialog) can drop its per-line "Add alarm line" button. */
	async function openAddAlarmLine(lineId: number, onRegistered?: () => void) {
		if (!lineId || lineId === 0xffffffff) return;
		const alarmLines = await fetchAlarmLines();
		if (!alarmLines) {
			notifications.error('Could not load alarm lines.', 3000);
			return;
		}
		if (alarmLines.lines.some((l) => (l.id >>> 0) === (lineId >>> 0))) {
			onRegistered?.();
			return;
		}
		modals.open(EditAlarmLine, {
			title: 'Add alarm line',
			titleIcon: Add,
			existingAlarmLines: alarmLines.lines,
			alarmLine: {
				id: lineId,
				name: `Line ${lineId}`,
				created: new Date(),
				acquisition: AlarmLineAcquisition.SignalProbe
			},
			onSaveAlarmLine: async (newAlarmLine: AlarmLine) => {
				modals.close();
				const ok = await postAlarmLines({
					...alarmLines,
					lines: [...alarmLines.lines, newAlarmLine]
				});
				if (ok) onRegistered?.();
			}
		});
	}

	/**
	 * Carry the alarm line from `source` onto `target`'s old FM module - the ID and the rotary
	 * position the gateway learned from the module's radio packets (a readout knows neither) or
	 * that was entered by hand - but only when `source`'s radio module serial confirms it's the SAME
	 * physical hardware. The rotary switch position is a property of the radio module,
	 * not the smoke detector - it should follow the module (e.g. when it's matched on a
	 * different / new device base), but must never leak onto an unrelated module just
	 * because the serial didn't match (e.g. the module was swapped on this base).
	 */
	function preserveLineIfSameModule(target: GeniusDevice, source: GeniusDevice) {
		if (
			!isOldFmModule(target.radioModule.model) ||
			(source.radioModule.sn ?? 0) <= 0 ||
			source.radioModule.sn !== target.radioModule.sn
		) {
			return;
		}
		if (!target.radioModule.lineId && source.radioModule.lineId) {
			target.radioModule.lineId = source.radioModule.lineId;
		}
		if (source.radioModule.lineCharacter) {
			target.radioModule.lineCharacter = source.radioModule.lineCharacter;
			target.radioModule.lineNumber = source.radioModule.lineNumber;
			target.radioModule.lineManual = source.radioModule.lineManual;
		}
	}

	/** Silently update an existing device at the given index, preserving location and position.
	 *  Status, activity log and alarms are kept by the gateway and need no care here. */
	async function silentUpdateDevice(index: number, newDevice: GeniusDevice) {
		const existing = geniusDevices.devices[index];
		newDevice.id = existing.id;
		newDevice.location = existing.location;
		newDevice.isAlarming = existing.isAlarming;
		preserveLineIfSameModule(newDevice, existing);
		const ok = await apiPutDevice(newDevice);
		if (ok) notifications.success('Readout data updated successfully.', 3000);
		afterDeviceSaved(newDevice);
	}

	function handleAcousticResult(data: TunerData) {
		const newDevice = tunerDataToGeniusDevice(data);
		const rwmSN = newDevice.smokeDetector.sn;
		const fmSN = newDevice.radioModule.sn;
		const match = matchAcousticResult(geniusDevices.devices, newDevice);

		switch (match.kind) {
			case 'all-new':
				acousticAddNew(newDevice);
				return;

			case 'rwm-match': {
				const existing = geniusDevices.devices[match.rwmIndex];
				modals.open(ConfirmDialog, {
					title: 'Device already exists',
					message:
						`Smoke detector SN ${rwmSN} already exists at "${existing.location}". ` +
						`Update with acoustic readout data? Location and alarm history will be preserved.`,
					labels: {
						cancel: { label: 'Cancel', icon: Cancel },
						confirm: { label: 'Update', icon: Check }
					},
					onConfirm: async () => {
						modals.close();
						await silentUpdateDevice(match.rwmIndex, newDevice);
					}
				});
				return;
			}

			case 'fm-match': {
				const existing = geniusDevices.devices[match.fmIndex];
				modals.open(ConfirmDialog, {
					title: 'Radio module already assigned',
					message:
						`Radio module SN ${fmSN} is currently assigned to device at "${existing.location}". ` +
						`Replacing will delete the alarm history of the previous device.`,
					labels: {
						cancel: { label: 'Cancel', icon: Cancel },
						confirm: { label: 'Replace', icon: Check }
					},
					onConfirm: () => {
						// Keep location and position. The gateway starts status, activity log and
						// alarm counter over when the serial of the smoke detector changes.
						newDevice.id = existing.id;
						newDevice.location = existing.location;
						// Same RM serial confirms this is the same physical module, just
						// moved to a different smoke-detector base - pre-fill its known
						// rotary line so the installer doesn't have to recall/re-enter it.
						preserveLineIfSameModule(newDevice, existing);
						modals.close();
						openDeviceEditor(newDevice, {
							title: 'Replace smoke detector',
							titleIcon: Replace,
							saveButtonLabel: 'Replace'
						});
					}
				});
				return;
			}

			case 'cross-match': {
				const deviceA = geniusDevices.devices[match.rwmIndex];
				const deviceB = geniusDevices.devices[match.fmIndex];
				const idsToDelete = [deviceA.id, deviceB.id];
				modals.open(ConfirmDialog, {
					title: 'Components found in different devices',
					message:
						`Smoke detector SN ${rwmSN} exists at "${deviceA.location}" and ` +
						`radio module SN ${fmSN} exists at "${deviceB.location}". ` +
						`Continuing will delete both devices and create a new one. ` +
						`Location and alarm history will be reset.`,
					labels: {
						cancel: { label: 'Cancel', icon: Cancel },
						confirm: { label: 'Continue', icon: Check }
					},
					onConfirm: () => {
						// Same RM serial confirms deviceB's module is the one in this
						// reading - carry its known rotary line into the new device.
						preserveLineIfSameModule(newDevice, deviceB);
						modals.close();
						acousticAddNew(newDevice, 'Delete previous & add device', idsToDelete);
					}
				});
				return;
			}
		}
	}

	function acousticAddNew(device: GeniusDevice, saveButtonLabel: string = 'Add', idsToDeleteFirst: number[] = []) {
		openDeviceEditor(device, {
			title: 'Add smoke detector',
			titleIcon: Add,
			saveButtonLabel,
			// Cross-match path: clean up superseded devices first. Not atomic across requests -
			// if a delete fails mid-flight the user sees the error and can retry.
			beforeSave: async () => {
				for (const id of idsToDeleteFirst) await apiDeleteDevice(id);
			}
		});
	}

	function handleDeviceReadout(targetIndex: number) {
		if (page.url.protocol !== 'https:') {
			notifications.error('Acoustic device detection requires a secure (HTTPS) connection.', 5000);
			return;
		}
		const target = geniusDevices.devices[targetIndex];
		modals.open(AcousticDetectionDialog, {
			title: 'Acoustic Device Readout',
			onSuccess: (data: TunerData) => {
				const newDevice = tunerDataToGeniusDevice(data);
				const rwmSN = newDevice.smokeDetector.sn;
				const fmSN = newDevice.radioModule.sn;
				const match = matchAcousticUpdate(geniusDevices.devices, newDevice, targetIndex);

				switch (match.kind) {
					case 'exact-match':
						silentUpdateDevice(targetIndex, newDevice);
						return;

					case 'fm-mismatch':
						modals.open(ConfirmDialog, {
							title: 'Radio module serial number mismatch',
							message:
								`The smoke detector SN ${rwmSN} matches the device at "${target.location}", but the received radio module SN (${fmSN}) differs from the stored one (${match.storedFmSN}). ` +
								`Replace the stored radio module SN with the received one and update the device?`,
							labels: {
								cancel: { label: 'Cancel', icon: Cancel },
								confirm: { label: 'Update', icon: Check }
							},
							onConfirm: async () => {
								modals.close();
								await silentUpdateDevice(targetIndex, newDevice);
							}
						});
						return;

					case 'different-device': {
						const other = geniusDevices.devices[match.rwmIndex];
						modals.open(ConfirmDialog, {
							title: 'Different device detected',
							message:
								`The received data matches the device at "${other.location}" (SN ${rwmSN}), not the selected device at "${target.location}". ` +
								`Update the detected device instead?`,
							labels: {
								cancel: { label: 'Cancel', icon: Cancel },
								confirm: { label: 'Update', icon: Check }
							},
							onConfirm: async () => {
								modals.close();
								await silentUpdateDevice(match.rwmIndex, newDevice);
							}
						});
						return;
					}

					case 'unknown':
						modals.open(ConfirmDialog, {
							title: 'Unknown device detected',
							message:
								`The received data does not match the device at "${target.location}" and is not known. ` +
								`Would you like to add it as a new device?`,
							labels: {
								cancel: { label: 'Cancel', icon: Cancel },
								confirm: { label: 'Add', icon: Check }
							},
							onConfirm: () => {
								modals.close();
								acousticAddNew(newDevice);
							}
						});
						return;

					case 'partial-mismatch':
						modals.open(InfoDialog, {
							title: 'Mismatched device',
							message:
								`The received data does not match the device at "${target.location}". ` +
								`The detected serial numbers partially match other known devices. ` +
								`You will be guided through the matching process.`,
							variant: 'warning',
							dismiss: { label: 'Continue', icon: Check },
							onDismiss: () => {
								modals.close();
								handleAcousticResult(data);
							}
						});
						return;
				}
			}
		});
	}

	const isSecureContext = $derived(page.url.protocol === 'https:');

	function checkImportedDeviceFaults(devices: GeniusDevice[]): void {
		const faulty = devices
			.filter((d) => d.readoutTime)
			.map((d) => ({
				sn: d.smokeDetector.sn,
				// status flags of the file, plus the readout fields that files from before v1.6.0 carry
				faults: [
					...new Set([
						...getDeviceFaults(d),
						...getSmokeDetectorFaults(d.smokeDetector),
						...getRadioModuleFaults(d.radioModule)
					])
				]
			}))
			.filter((x) => x.faults.length > 0);
		if (faulty.length === 0) return;
		const items = faulty
			.map((x) => '<li><strong>SN ' + x.sn + '</strong>: ' + x.faults.join(', ') + '</li>')
			.join('');
		modals.open(InfoDialog, {
			title:
				faulty.length === 1 ? 'Smoke Detector Fault Detected' : 'Smoke Detector Faults Detected',
			message:
				'<ul>' +
				items +
				'</ul>' +
				'<br><strong>If these detectors are still in use, they should be replaced as soon as possible.</strong>',
			variant: 'error',
			onDismiss: () => modals.close()
		});
	}

	function openDeviceDetails(index: number) {
		modals.open(DeviceDetailsDialog, {
			title: 'Device Details',
			device: geniusDevices.devices[index],
			onReadout: () => handleDeviceReadout(index),
			onSetLine: () => handleEdit(index),
			onResetStatus: () => confirmResetStatus(index)
		});
	}

	function confirmResetStatus(index: number) {
		const device = geniusDevices.devices[index];
		modals.close();
		modals.open(ConfirmDialog, {
			title: 'Reset smoke detector status',
			message:
				`Reset all reported faults of the smoke detector <strong>${device.smokeDetector.sn} (${device.location})</strong>?` +
				`<br><br>Do this once the fault has been fixed or the device replaced. ` +
				`The reported faults then read <strong>Unknown</strong>, not OK - until the smoke detector reports them again or an acoustic readout shows their state.`,
			labels: {
				cancel: { label: 'Cancel', icon: Cancel },
				confirm: { label: 'Reset', icon: Check }
			},
			confirmClass: 'btn-warning',
			onConfirm: async () => {
				modals.close();
				await apiResetStatus(device.id);
			}
		});
	}

	let pdfGenerating = $state(false);

	function handleGenerateReport() {
		pdfGenerating = true;
		const devices = $state.snapshot(geniusDevices).devices;
		const headers: Record<string, string> = {
			Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
			'Content-Type': 'application/json'
		};
		modals.open(PdfReportDialog, {
			task: async (onProgress) => {
				try {
					onProgress('Fetching report data');
					const [reportRes, systemRes, wifiRes] = await Promise.all([
						fetch('/rest/report-settings', { headers }),
						fetch('/rest/systemStatus', { headers }),
						fetch('/rest/wifiStatus', { headers })
					]);
					const reportSettings: ReportSettings = await reportRes.json();
					const systemInfo: StaticSystemInformation = await systemRes.json();
					// only the host name is needed: the WiFi status has it, without the WiFi passwords
					const wifiStatus: WifiStatus = await wifiRes.json();
					const { generateSmokeDetectorReport } = await import('./pdfReport');
					await generateSmokeDetectorReport(
						devices,
						reportSettings,
						{ hostname: wifiStatus.hostname ?? '', firmwareVersion: systemInfo.firmware_version },
						onProgress
					);
				} finally {
					pdfGenerating = false;
				}
			}
		});
	}

	let files = $state<FileList | undefined>(undefined);
	let fileInput = $state<HTMLInputElement | undefined>(undefined);

	/**
	 * v0 schema kept around so migrations can read it without `any` casts.
	 * - model 0 in v0 == GeniusPlusX (now 3) / FmBasisX (now 4)
	 * - radioModule.productionDate was removed entirely in v1
	 */
	type LegacyGeniusDevice = {
		smokeDetector: { model?: number; [k: string]: unknown };
		radioModule: { model?: number; productionDate?: unknown; [k: string]: unknown };
		[k: string]: unknown;
	};

	function migrateGeniusDevices(data: GeniusDevices, fromVersion: number): void {
		if (fromVersion < 1) {
			for (const dev of data.devices as unknown as LegacyGeniusDevice[]) {
				if (dev.smokeDetector.model === 0) dev.smokeDetector.model = 3;
				if (dev.radioModule.model === 0) dev.radioModule.model = 4;
				delete dev.radioModule.productionDate;
			}
		}
		if (fromVersion < 2) {
			// Old FM modules (FM.Basis / FM.Pro) cannot expose a trustworthy line. Earlier
			// backups stored the unreliable acoustic line; purge it unless entered by hand,
			// so the device surfaces as "Line not known".
			for (const dev of data.devices) {
				const rm = dev.radioModule;
				if (isOldFmModule(rm.model) && !rm.lineManual) {
					rm.lineId = undefined;
					rm.lineCharacter = undefined;
					rm.lineNumber = undefined;
				}
			}
		}
	}

	function clearAlarmingDevices(devices: GeniusDevice[]): void {
		for (const device of devices) {
			if (!device.isAlarming) continue;
			device.isAlarming = false;
			// Files written before v1.6.0 carry the alarms as a list of their own
			const legacyAlarms = (device as { alarms?: GeniusAlarm[] }).alarms ?? [];
			if (legacyAlarms.length > 0) {
				const lastAlarm = legacyAlarms[legacyAlarms.length - 1];
				if (lastAlarm.endingReason === GeniusAlarmEnding.AlarmActive) {
					lastAlarm.endTime = new Date();
					lastAlarm.endingReason = GeniusAlarmEnding.ByImport;
				}
			}
			for (const event of device.events ?? []) {
				if (
					event.type === EVENT_ALARM &&
					(event.endingReason ?? GeniusAlarmEnding.AlarmActive) === GeniusAlarmEnding.AlarmActive
				) {
					event.end = new Date();
					event.endingReason = GeniusAlarmEnding.ByImport;
				}
			}
		}
	}

	$effect(() => {
		if (!files) return;
		// Note that `files` is of type `FileList`, not an Array:
		// https://developer.mozilla.org/en-US/docs/Web/API/FileList
		const reader = new FileReader();
		let cancelled = false;
		reader.onload = async () => {
			if (cancelled) return;
			const CURRENT_VERSION = DEVICES_FILE_VERSION;
			const fileContent = reader.result as string;
			try {
				const importedGeniusDevices = JSON.parse(fileContent, jsonDateReviver) as GeniusDevices;
				const fileVersion = importedGeniusDevices?.version ?? 0;

				if (!importedGeniusDevices || !Array.isArray(importedGeniusDevices.devices)) {
					notifications.error('Invalid smoke detectors format.', 3000);
				} else if (fileVersion > CURRENT_VERSION) {
					modals.open(InfoDialog, {
						title: 'Incompatible File Version',
						message: `The file has version <strong>v${fileVersion}</strong>, but version <strong>v${CURRENT_VERSION}</strong> is required.<br><br>Please export a fresh backup from a current device before importing.`,
						variant: 'error',
						onDismiss: () => modals.close()
					});
				} else {
					if (fileVersion < CURRENT_VERSION) {
						migrateGeniusDevices(importedGeniusDevices, fileVersion);
					}

					// One dialog follows the import through all its steps - upload, saving on the
					// gateway, Home Assistant - and says in the end what was done, including that
					// an older file was migrated.
					const finishImport = () => {
						modals.open(DeviceImportDialog, {
							totalDevices: importedGeniusDevices.devices.length,
							haEnabled: isHaEnabled(),
							migrationNote:
								fileVersion < CURRENT_VERSION
									? `The file was an older backup (v${fileVersion}) and was migrated to the current format (v${CURRENT_VERSION}). Export a fresh backup.`
									: undefined,
							task: (onProgress, signal) =>
								replaceAllDevices(importedGeniusDevices.devices, onProgress, signal),
							onSuccess: () => checkImportedDeviceFaults(importedGeniusDevices.devices)
						});
					};

					// Entity IDs in Home Assistant follow the location. An import that changes the
					// location of a known detector renames its entities - the same consequence the
					// detector editor warns about, so ask before importing.
					const confirmLocationsThenImport = async () => {
						const changed = importedGeniusDevices.devices.flatMap((imported) => {
							const current = geniusDevices.devices.find((d) => d.id === imported.id);
							return current && current.location !== imported.location
								? [{ from: current.location, to: imported.location }]
								: [];
						});
						// Asked for every import: the answer also tells the import dialog whether
						// Home Assistant is one of its steps.
						const renamesEntities = await loadHaRenameOption();
						if (changed.length === 0 || !renamesEntities) {
							finishImport();
							return;
						}

						const MAX_LISTED = 5;
						const list = changed
							.slice(0, MAX_LISTED)
							.map((c) => `&bull; ${escapeHtml(c.from)} &rarr; <strong>${escapeHtml(c.to)}</strong>`)
							.join('<br>');
						const more =
							changed.length > MAX_LISTED ? `<br>&bull; and ${changed.length - MAX_LISTED} more` : '';
						const one = changed.length === 1;
						modals.open(ConfirmDialog, {
							title: 'Import Changes Locations',
							message: `The import changes the location of <strong>${changed.length}</strong> smoke detector${one ? '' : 's'}:<br><br>${list}${more}<br><br>${one ? 'Its' : 'Their'} entities in Home Assistant are renamed to match. Automations, scripts and dashboards that use the old entity IDs must be updated.`,
							labels: {
								cancel: { label: 'Cancel', icon: Cancel },
								confirm: { label: 'Import', icon: Load }
							},
							onConfirm: () => {
								modals.close();
								finishImport();
							}
						});
					};

					// An import replaces the list: detectors of the gateway that are not in the file are
					// removed - also from Home Assistant, which the gateway tells over MQTT. If it
					// cannot be told right now, ask first and name the detectors that would stay there.
					const confirmHaThenImport = async () => {
						const dropped = geniusDevices.devices
							.filter((d) => !importedGeniusDevices.devices.some((i) => i.id === d.id))
							.map((d) => d.location);
						if (dropped.length === 0 || !(await homeAssistantCutOff())) {
							void confirmLocationsThenImport();
							return;
						}
						modals.open(ConfirmDialog, {
							title: 'Import Removes Smoke Detectors',
							message:
								`The import removes <strong>${dropped.length}</strong> smoke detector${dropped.length === 1 ? '' : 's'} ` +
								`of the gateway that ${dropped.length === 1 ? 'is' : 'are'} not in the file.` +
								cutOffWarning('smoke detector', dropped, importedGeniusDevices.devices.length),
							labels: {
								cancel: { label: 'Cancel', icon: Cancel },
								confirm: { label: 'Import', icon: Load }
							},
							onConfirm: () => {
								modals.close();
								void confirmLocationsThenImport();
							}
						});
					};

					const alarmingCount = importedGeniusDevices.devices.filter((d) => d.isAlarming).length;
					if (alarmingCount > 0) {
						modals.open(ConfirmDialog, {
							title: 'Alarming Devices in Import',
							message: `<strong>${alarmingCount}</strong> device(s) in the import file are marked as alarming.<br><br>Keeping the alarm state may trigger automations in connected integrations (e.g. Home Assistant) - useful for testing purposes.`,
							labels: {
								cancel: { label: 'Keep Alarm State', icon: BellRinging },
								confirm: { label: 'Clear Alarm State', icon: BellOff }
							},
							confirmClass: 'btn-success',
							cancelClass: 'btn-warning',
							onCancel: () => {
								modals.close();
								void confirmHaThenImport();
							},
							onConfirm: () => {
								modals.close();
								clearAlarmingDevices(importedGeniusDevices.devices);
								void confirmHaThenImport();
							}
						});
					} else {
						void confirmHaThenImport();
					}
				}
			} catch (error) {
				console.error('Error parsing file:', error);
				notifications.error('Error parsing file.', 3000);
			}

			// Reset files and clear input value to allow re-selection of the same file
			files = undefined;
			if (fileInput) {
				fileInput.value = '';
			}
		};

		reader.onerror = (ev) => {
			if (cancelled) return;
			console.log('Error reading the file:', ev);
			notifications.error('Error reading file.', 3000);
			files = undefined;
			if (fileInput) fileInput.value = '';
		};

		reader.readAsText(files[0]);

		// Cleanup: if the component unmounts (or `files` changes) before the
		// read finishes, abort the FileReader and ignore any late callbacks.
		return () => {
			cancelled = true;
			reader.onload = null;
			reader.onerror = null;
			if (reader.readyState === FileReader.LOADING) reader.abort();
		};
	});
</script>

{#if $user.admin}
	<div class="mx-0 my-1 flex flex-col space-y-4 sm:mx-8 sm:my-8">
		<SettingsCard collapsible={false} maxwidth="max-w-xl md:max-w-3xl" overflowY="visible">
			{#snippet icon()}
				<SmokeDetector class="h-6 w-6" />
			{/snippet}
			{#snippet title()}
				<span>Genius Devices</span>
			{/snippet}
			{#snippet actions()}
				<div class="tooltip tooltip-bottom" data-tip="Add smoke detector">
					<button
						class="btn btn-primary btn-md"
						aria-label="Add smoke detector"
						disabled={!geniusDevices.isLoaded}
						onclick={handleNewGeniusDevice}
					>
						<Add class="h-6 w-6" />
					</button>
				</div>
				<div
					class="tooltip tooltip-bottom"
					data-tip={isSecureContext
						? 'Add smoke detector via acoustic detection'
						: 'Acoustic device detection requires a secure (HTTPS) connection'}
				>
					<button
						class={isSecureContext
							? 'btn btn-primary btn-md'
							: 'btn btn-warning btn-md'}
						aria-label={isSecureContext
							? 'Add smoke detector via acoustic detection'
							: 'Acoustic device detection requires a secure (HTTPS) connection'}
						disabled={!geniusDevices.isLoaded}
						onclick={handleAcousticDetection}
					>
						<span class="relative inline-flex">
							<Microphone class="h-6 w-6" />
							{#if isSecureContext}
								<Add class="absolute -bottom-1 -right-1 h-3.5 w-3.5" />
							{:else}
								<Cancel class="absolute -bottom-1 -right-1 h-3.5 w-3.5" />
							{/if}
						</span>
					</button>
				</div>
				<div
					class="tooltip tooltip-bottom"
					data-tip="Discover directly reachable detectors"
				>
					<button
						class="btn btn-primary btn-md"
						aria-label="Probe signal strength of reachable modules"
						disabled={!geniusDevices.isLoaded || probing || cc1101Status.off}
						onclick={handleProbeSignal}
					>
						{#if probing}
							<span class="loading loading-spinner h-6 w-6"></span>
						{:else}
							<Radar class="h-6 w-6" />
						{/if}
					</button>
				</div>
				<div class="tooltip tooltip-left" data-tip="Load smoke detector configuration from file">
					<label
						for="upload"
						class="btn btn-primary btn-md"
						class:btn-disabled={!geniusDevices.isLoaded}
						aria-label="Load smoke detector configuration from file"
					>
						<Load class="h-6 w-6" />
					</label>
					<input
						bind:files
						bind:this={fileInput}
						id="upload"
						type="file"
						class="hidden"
						disabled={!geniusDevices.isLoaded}
					/>
				</div>
				<div class="tooltip tooltip-left" data-tip="Save smoke detector configuration to file">
					<button
						class="btn btn-primary btn-md"
						aria-label="Save smoke detector configuration to file"
						disabled={!geniusDevices.isLoaded}
						onclick={() =>
							downloadObjectAsJson(
								{ version: DEVICES_FILE_VERSION, devices: geniusDevices.devices },
								'genius-smoke-detectors'
							)}
					>
						<Save class="h-6 w-6" />
					</button>
				</div>
				{#if lineGroups.length > 1}
					<!-- only offered when there is something to group -->
					<div
						class="tooltip tooltip-left"
						data-tip={grouped ? 'Show as one list' : 'Group by alarm line'}
					>
						<button
							class="btn btn-md {grouped ? 'btn-primary' : 'btn-outline btn-primary'}"
							aria-label="Group smoke detectors by alarm line"
							aria-pressed={grouped}
							onclick={() => lineGrouping.set(!grouped)}
						>
							<IconGroupByLine class="h-6 w-6" />
						</button>
					</div>
				{/if}
				<div class="tooltip tooltip-left" data-tip="Generate PDF report">
					<button
						class="btn btn-primary btn-md"
						aria-label="Generate PDF report"
						disabled={!geniusDevices.isLoaded ||
							geniusDevices.devices.length === 0 ||
							pdfGenerating}
						onclick={handleGenerateReport}
					>
						{#if pdfGenerating}
							<span class="loading loading-spinner loading-sm"></span>
						{:else}
							<ClipboardList class="h-6 w-6" />
						{/if}
					</button>
				</div>
				<div class="tooltip tooltip-left" data-tip="Delete all smoke detectors">
					<button
						class="btn btn-error btn-md"
						aria-label="Delete all smoke detectors"
						disabled={!geniusDevices.isLoaded || geniusDevices.devices.length === 0}
						onclick={confirmDeleteAll}
					>
						<DeleteAll class="h-6 w-6" />
					</button>
				</div>
			{/snippet}
			{#if !geniusDevices.isLoaded}
				<div class="divider my-0"></div>
				<div class="flex justify-center p-6">
					<Spinner text="" />
				</div>
			{:else if geniusDevices.devices.length === 0}
				<div class="divider my-0"></div>
				<div class="flex flex-col items-center justify-center p-4 text-sm text-gray-500">
					<p class="mb-4 font-semibold">No smoke detectors configured yet.</p>
					<p class="mx-20 text-center">Click the "+" button to add your first smoke detector.</p>
				</div>
			{:else}
				<div transition:slide|local={{ duration: 300, easing: cubicOut }}>
					<!-- Header row -->
					<div
						class="hidden md:grid grid-cols-[30px_1fr_1fr_1fr_65px_72px_120px] gap-2 bg-base-200 px-4 py-2 rounded-t-lg font-bold text-sm"
					>
						<div></div>
						<!-- Space for grip icon -->
						<div>Location</div>
						<div>Smoke Detector</div>
						<div>Radio Module</div>
						<div class="text-center">Alarms</div>
						<div class="text-center">Service</div>
						<div class="text-right">Manage</div>
					</div>

					{#snippet deviceRow(device: GeniusDevice, index: number)}
						<SmokeDetectorRow
							{device}
							{index}
							onEdit={handleEdit}
							onDelete={confirmDelete}
							onAlarmLog={handleAlarmLog}
							onDetails={openDeviceDetails}
						/>
					{/snippet}

					{#if grouped}
						<!-- One draggable list per alarm line -->
						<div class="space-y-3">
							{#each lineGroups as group (group.key)}
								<section>
									<AlarmLineHeading
										{group}
										class="px-3 pb-1 pt-2"
										collapsed={collapsedLines[group.key]}
										onToggle={() => (collapsedLines[group.key] = !collapsedLines[group.key])}
									/>
									{#if !collapsedLines[group.key]}
										<DraggableList
											items={group.devices}
											onReorder={handleGroupReorder}
											useHandleMode={true}
											class="space-y-1"
										>
											{#snippet children({ item: device }: { item: GeniusDevice; index: number })}
												{@render deviceRow(device, geniusDevices.devices.findIndex((d) => d.id === device.id))}
											{/snippet}
										</DraggableList>
									{/if}
								</section>
							{/each}
						</div>
					{:else}
						<!-- Draggable device list -->
						<DraggableList
							items={geniusDevices.devices}
							onReorder={handleDeviceReorder}
							useHandleMode={true}
							class="space-y-1"
						>
							{#snippet children({ item: device, index }: { item: GeniusDevice; index: number })}
								{@render deviceRow(device, index)}
							{/snippet}
						</DraggableList>
					{/if}
				</div>
			{/if}
		</SettingsCard>
	</div>
{/if}
