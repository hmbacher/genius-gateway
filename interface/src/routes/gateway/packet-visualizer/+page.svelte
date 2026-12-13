<script lang="ts">
	import type { PageData } from './$types';
	import { onDestroy, onMount } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { modals } from 'svelte-modals';
	import { user } from '$lib/stores/user';
	import { page } from '$app/state';
	import { notifications } from '$lib/components/toasts/notifications';
	import type {
		VisualizerSettings,
		PacketType,
		Packet,
		CommissioningInfo,
		CommissioningProbeResponseInfo,
		AlarmLines,
		StatusChangeInfo,
		NamedModuleInfo,
		LineClockInfo,
		WSLoggerSettings
	} from '$lib/types/models';
	import {geniusDevices} from '$lib/stores/geniusDevices.svelte';
	import { GATEWAY_NAME } from '$lib/genius/entity';
	import {
		PacketTypes,
		PacketTypeNames,
		StatusChangePacketTypeNames,
		MSG_FAMILY_POS,
		MSG_TYPE_POS
	} from '$lib/types/models';
	import { jsonDateReviver } from '$lib/utils/misc';
	import { deserializePacket, downloadPacketAsJson, packetSerializer } from '$lib/utils/serialization';
	import { copyText } from '$lib/utils/clipboard';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import GeniusPacket from '$lib/components/genius/GeniusPacket.svelte';
	import Spinner from '$lib/components/Spinner.svelte';
	import IconLogs from '~icons/tabler/logs';
	import IconTrash from '~icons/tabler/trash';
	import IconOK from '~icons/tabler/check';
	import IconCancel from '~icons/tabler/x';
	import IconSettings from '~icons/tabler/adjustments-alt';
	import IconCopy from '~icons/tabler/copy';
	import IconSave from '~icons/tabler/device-floppy';
	import IconLoad from '~icons/tabler/folder-open';
	import IconExpandAll from '~icons/tabler/arrows-maximize';
	import IconCollapseAll from '~icons/tabler/arrows-minimize';
	import Info from '~icons/tabler/info-circle';
	import IconPlugOff from '~icons/tabler/plug-connected-x';

	const OFFSET_TIMESTAMP = 0; // Offset for the timestamp in the byte array
	const OFFSET_DATA_LENGTH = 76; // Offset for the data length in the byte array
	const OFFSET_DATA_START = 9; // Offset where the actual data starts in the byte array
	const GATEWAY_SN = 0xfffffffe; // 4294967294 - Genius Gateway's own radio module ID (originator/forwarder of self-sent packets)

	interface Props {
		data: PageData;
	}

	let { data }: Props = $props();

	let vizSettings: VisualizerSettings = $state({
		showDetails: true,
		showMetadata: true
	});

	let packets: Packet[] = $state([]);

	// Per-packet byte-strip expansion state. Default: all collapsed.
	let expandedPackets = new SvelteSet<number>();

	function toggleExpand(id: number) {
		if (expandedPackets.has(id)) {
			expandedPackets.delete(id);
		} else {
			expandedPackets.add(id);
		}
	}

	function expandAll() {
		expandedPackets.clear();
		for (const p of packets) expandedPackets.add(p.id);
	}

	function collapseAll() {
		expandedPackets.clear();
	}

	function determinePacketType(data: Uint8Array): PacketType | null {
		for (const type of PacketTypes) {
			if (data.length !== type.packetLength) continue;
			// Discriminators: the on-air message-family byte (offset 26) and message-type byte
			// (offset 27), like the radio module.
			if (data.length <= MSG_TYPE_POS) continue;
			if (data[MSG_FAMILY_POS] !== type.familyByte || data[MSG_TYPE_POS] !== type.typeByte) continue;
			let identifiersMatch = true;
			if (type.identifiers && Array.isArray(type.identifiers)) {
				for (const { byteNr, value, mask } of type.identifiers) {
					if ((mask === undefined ? data[byteNr] : data[byteNr] & mask) !== value) {
						identifiersMatch = false;
						break;
					}
				}
			}
			if (identifiersMatch) {
				return type;
			}
		}
		// No predefined type matches
		return null;
	}

	function interpretPacket(packet: Packet) {
		let dv = new DataView(packet.data.buffer, packet.data.byteOffset, packet.data.byteLength);

		// Common packet properties
		packet.generalInfo = {
			remainingTxTime: dv.getUint16(1, true),
			firstRadioModuleSN: dv.getUint32(9),
			firstLocation: getDetectorLocationByRadioModuleSN(dv.getUint32(9)),
			secondRadioModuleSN: dv.getUint32(14),
			secondLocation: getDetectorLocationByRadioModuleSN(dv.getUint32(14)),
			lineID: dv.getUint32(18),
			lineName: getAlarmLineNameByID(dv.getUint32(18)),
			hops: 15 - dv.getUint8(22)
		};

		// Specific packet properties
		if (packet.type?.name === PacketTypeNames.Comissioning) {
			// Alarm Line Comissioning
			packet.specificInfo = {
				newLineID: dv.getUint32(28),
				timeStr: `${dv.getUint8(32).toString().padStart(2, '0')}:${dv.getUint8(33).toString().padStart(2, '0')}:${dv.getUint8(34).toString().padStart(2, '0')}`
			} as CommissioningInfo;
		} else if (packet.type?.name === PacketTypeNames.CommissioningProbeResponse) {
			// Device CommissioningProbe Response
			packet.specificInfo = {
				requestingRadioModule: dv.getUint32(28),
				requestingLocation: getDetectorLocationByRadioModuleSN(dv.getUint32(28))
			} as CommissioningProbeResponseInfo;
		} else if (packet.type && StatusChangePacketTypeNames.includes(packet.type.name)) {
			// Status change (Start Alarm / Stop Alarm are its alarm-bit cases)
			packet.specificInfo = {
				setMask: dv.getUint16(28, true),
				clearedMask: dv.getUint16(30, true),
				smokeDetector: dv.getUint32(32, true),
				location: getDetectorLocationBySmokeDetectorSN(dv.getUint32(32, true))
			} as StatusChangeInfo;
		} else if (
			packet.type?.name === PacketTypeNames.ModuleMissing ||
			packet.type?.name === PacketTypeNames.ModulePresent
		) {
			// Radio link supervision: the radio module that is reported missing / confirmed present
			packet.specificInfo = {
				radioModule: dv.getUint32(28),
				location: getDetectorLocationByRadioModuleSN(dv.getUint32(28))
			} as NamedModuleInfo;
		} else if (packet.type?.name === PacketTypeNames.LineClock) {
			packet.specificInfo = {
				timeStr: `${dv.getUint8(28).toString().padStart(2, '0')}:${dv.getUint8(29).toString().padStart(2, '0')}:${dv.getUint8(30).toString().padStart(2, '0')}`,
				day: dv.getUint16(31, true)
			} as LineClockInfo;
		}
	}

	function calculateHash(data: Uint8Array): number {
		let hash = 2166136261; // FNV-1a 32-bit offset basis
		for (let i = 3; i < data.length; i++) {
			// Skip first 3 bytes (0x02 and two counter bytes)
			hash ^= data[i];
			hash = (hash * 16777619) >>> 0; // FNV-1a 32-bit prime
		}
		return hash;
	}

	async function getWSLoggerSettings(): Promise<WSLoggerSettings | null> {
		try {
			const response = await fetch('/rest/wslogger', {
				method: 'GET',
				headers: {
					Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});

			return await response.json();
		} catch (error) {
			console.error('Error:', error);
		}
		return null;
	}

	/** First wait before connecting again; doubles up to RETRY_MAX_MS while the logger cannot be reached. */
	const RETRY_MIN_MS = 2000;
	const RETRY_MAX_MS = 15000;
	/** How often a disabled logger is checked again. */
	const DISABLED_RECHECK_MS = 10000;

	/**
	 * State of the connection to the WebSocket logger: a connection that is refused or lost (gateway
	 * restart, too many connections, logger switched off) is made again by itself, and the page says so.
	 */
	type LoggerConnection = 'connecting' | 'connected' | 'reconnecting' | 'disabled';

	let ws: WebSocket | null = null;
	let loggerEnabled: boolean = $state(true);
	let connection: LoggerConnection = $state('connecting');
	let retryTimer: ReturnType<typeof setTimeout> | undefined;
	let retryDelayMs = RETRY_MIN_MS;
	let destroyed = false;
	let warnedDisabled = false;

	function handleLoggerMessage(ev: MessageEvent) {
		if (ev.data instanceof ArrayBuffer) {
			let dv = new DataView(ev.data);
			let datalength = dv.getUint32(OFFSET_DATA_LENGTH, true);
			let timestamp = dv.getUint32(OFFSET_TIMESTAMP, true);
			let databuf = new Uint8Array(ev.data, OFFSET_DATA_START, datalength);

			let lastpacket = packets.length > 0 ? packets[packets.length - 1] : null;
			let hash = calculateHash(databuf);

			if (lastpacket && lastpacket.hash === hash) {
				// Packet with this hash already exists, so just update the last packet
				lastpacket.counter++;
				lastpacket.timestampLast = dv.getUint32(OFFSET_TIMESTAMP, true);
			} else {
				// New packet, so create a new entry
				packets.push({
					id: packets.length + 1,
					timestampFirst: timestamp,
					timestampLast: timestamp,
					type: determinePacketType(databuf),
					data: databuf,
					counter: 1,
					hash: hash,
					generalInfo: null,
					specificInfo: null
				});

				// Interpret the packet
				interpretPacket(packets[packets.length - 1]);
			}
		}
	}

	function scheduleConnect(delayMs: number) {
		clearTimeout(retryTimer);
		if (!destroyed) retryTimer = setTimeout(connectLogger, delayMs);
	}

	/** Waits longer after every failed attempt, up to RETRY_MAX_MS. */
	function retryLater() {
		connection = 'reconnecting';
		scheduleConnect(retryDelayMs);
		retryDelayMs = Math.min(retryDelayMs * 2, RETRY_MAX_MS);
	}

	async function connectLogger() {
		if (destroyed) return;
		const loggerSettings: WSLoggerSettings | null = await getWSLoggerSettings();
		if (destroyed) return;
		if (!loggerSettings) {
			// Gateway not reachable (restart, network) - try again
			retryLater();
			return;
		}
		loggerEnabled = loggerSettings.wsLoggerEnabled;
		if (!loggerEnabled) {
			if (!warnedDisabled) notifications.warning('WebSocket Logger is disabled.', 3000);
			warnedDisabled = true;
			connection = 'disabled';
			retryDelayMs = RETRY_MIN_MS;
			scheduleConnect(DISABLED_RECHECK_MS);
			return;
		}

		const ws_protocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
		// Named, so the WebSocket Logger page lists it as the Packet Visualizer. The logger admits a
		// client with the access token of a signed-in user (a browser cannot send it as a header).
		const token = page.data.features.security
			? '&access_token=' + encodeURIComponent($user.bearer_token)
			: '';
		const socket = new WebSocket(
			`${ws_protocol}://${window.location.host}/ws/logger?client=packet-visualizer${token}`
		);
		ws = socket;
		socket.binaryType = 'arraybuffer';

		socket.onopen = () => {
			connection = 'connected';
			retryDelayMs = RETRY_MIN_MS;
			console.log('WebSocket opened. Waiting for packets...');
		};

		socket.onmessage = handleLoggerMessage;

		socket.onerror = (ev) => {
			console.log('WebSocket error.', ev);
		};

		// Refused or lost: connect again (onclose also follows every error)
		socket.onclose = () => {
			if (ws !== socket) return;
			ws = null;
			console.log('WebSocket closed.');
			if (!destroyed) retryLater();
		};
	}

	onMount(async () => {
		connectLogger();
		await getAlarmLines();
	});

	onDestroy(() => {
		destroyed = true;
		clearTimeout(retryTimer);
		ws?.close();
	});

	let alarmLines: AlarmLines = $state({ lines: [] });

	async function getAlarmLines() {
		try {
			const response = await fetch('/rest/alarm-lines', {
				method: 'GET',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});

			alarmLines = JSON.parse(await response.text(), jsonDateReviver);
		} catch (error) {
			console.error('Error:', error);
		}
		return;
	}

	async function getVizualizerSettings() {
		try {
			const response = await fetch('/rest/packet-visualizer', {
				method: 'GET',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});

			vizSettings = await response.json();
		} catch (error) {
			console.error('Error:', error);
		}
		return;
	}

	async function postVizualizerSettings(settings: VisualizerSettings) {
		try {
			const response = await fetch('/rest/packet-visualizer', {
				method: 'POST',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				},
				body: JSON.stringify(settings)
			});

			if (response.status == 200) {
				notifications.success('Packet visualizer settings updated.', 3000);
				vizSettings = await response.json();
			} else {
				notifications.error('Updating packet visualizer settings failed.', 3000);
			}
		} catch (error) {
			console.error('Error:', error);
		}
		return;
	}

	function handleClearPacketsLog() {
		modals.open(ConfirmDialog, {
			title: 'Confirm',
			message: 'Are you sure you want to clear the packet logs?',
			labels: {
				cancel: { label: 'Abort', icon: IconCancel },
				confirm: { label: 'Clear', icon: IconTrash }
			},
			onConfirm: () => {
				packets = [];
				modals.close();
			}
		});
	}

	async function handleCopyLog() {
		// The format of a saved file, so a copied log can be loaded again
		if (await copyText(JSON.stringify(packets, packetSerializer, 2))) {
			notifications.success('Packets log copied to clipboard.', 3000);
		} else {
			notifications.error('Copying failed - save the packets log to a file instead.', 5000);
		}
	}

	function getDetectorLocationByRadioModuleSN(sn: number): string {
		if (sn === GATEWAY_SN) return GATEWAY_NAME;
		return geniusDevices.devices.find((device) => device.radioModule.sn === sn)?.location || 'Unknown';
	}

	function getDetectorLocationBySmokeDetectorSN(sn: number): string {
		if (sn === GATEWAY_SN) return GATEWAY_NAME;
		return (
			geniusDevices.devices.find((device) => device.smokeDetector.sn === sn)?.location || 'Unknown'
		);
	}

	function getAlarmLineNameByID(id: number): string {
		if (id === 0) {
			return 'Not set';
		} else if (id === 0xffffffff) {
			return 'Broadcast';
		} else return alarmLines.lines.find((line) => line.id === id)?.name || 'Unknown';
	}

	let files: any = $state();

	$effect(() => {
		if (files) {
			// Note that `files` is of type `FileList`, not an Array:
			// https://developer.mozilla.org/en-US/docs/Web/API/FileList
			const reader = new FileReader();
			reader.onload = () => {
				const fileContent = reader.result as string;
				try {
					packets = deserializePacket(fileContent) as Packet[];
					if (!packets) {
						notifications.error('Invalid packets log format.', 5000);
						files = null; // Reset files to allow re-selection
						return;
					}

					modals.open(ConfirmDialog, {
						title: 'Re-analyze packets?',
						message: 'Do you want to re-analyze the imported packets?',
						labels: {
							cancel: { label: 'No', icon: IconCancel },
							confirm: { label: 'Yes', icon: IconOK }
						},
						onConfirm: () => {
							packets.forEach((packet) => {
								packet.type = determinePacketType(packet.data);
								interpretPacket(packet);
							});
							modals.close();
						}
					});

					notifications.success('Packets log imported.', 3000);
				} catch (error) {
					console.error('Error parsing file:', error);
					notifications.error('Error parsing file.', 5000);
				}

				// Reset files after processing to allow re-selection of the same file
				files = null;
			};

			reader.onerror = (ev) => {
				console.log('Error reading the file:', ev);
				notifications.error('Error reading file.', 5000);
				// Reset files on error to allow re-selection
				files = null;
			};

			reader.readAsText(files[0]);
		}
	});
</script>

<SettingsCard collapsible={true}>
	{#snippet icon()}
		<IconSettings class="h-6 w-6" />
	{/snippet}
	{#snippet title()}
		<span>Visualizer Settings</span>
	{/snippet}
	{#await getVizualizerSettings()}
		<Spinner />
	{:then nothing}
		<!-- "fieldset" as in the other forms: it sets the size of the labels -->
		<div class="fieldset gap-2 py-0">
			<label class="label cursor-pointer justify-start gap-2 items-center whitespace-normal">
				<input
					type="checkbox"
					class="toggle toggle-primary shrink-0"
					bind:checked={vizSettings.showDetails}
					onchange={() => postVizualizerSettings(vizSettings)}
				/>
				<span class="min-w-0">Show packet details (data interpretation and highlighting)</span>
			</label>
			<label class="label cursor-pointer justify-start gap-2 items-center whitespace-normal">
				<input
					type="checkbox"
					class="toggle toggle-primary shrink-0"
					bind:checked={vizSettings.showMetadata}
					onchange={() => postVizualizerSettings(vizSettings)}
				/>
				<span class="min-w-0">Show meta data of packets (packet number, receive timestamp, repetition, etc.)</span>
			</label>
		</div>
	{/await}
</SettingsCard>

<SettingsCard collapsible={false} maxwidth={expandedPackets.size === 0 ? 'max-w-2xl' : 'max-w-5xl'}>
	{#snippet icon()}
		<IconLogs class="h-6 w-6" />
	{/snippet}
	{#snippet title()}
		<span>Genius Packets</span>
	{/snippet}
	{#snippet actions()}
		<div class="flex items-center gap-2">
			<div class="tooltip tooltip-left" data-tip="Expand all packets">
				<button class="btn btn-primary btn-md" onclick={expandAll} disabled={packets.length === 0}>
					<IconExpandAll class="h-6 w-6" />
				</button>
			</div>
			<div class="tooltip tooltip-left" data-tip="Collapse all packets">
				<button class="btn btn-primary btn-md" onclick={collapseAll} disabled={packets.length === 0}>
					<IconCollapseAll class="h-6 w-6" />
				</button>
			</div>
		</div>
		<div class="flex items-center gap-2">
			<div class="tooltip tooltip-left" data-tip="Copy packet data to clipboard">
				<button class="btn btn-primary btn-md" onclick={handleCopyLog} disabled={packets.length === 0}>
					<IconCopy class="h-6 w-6" />
				</button>
			</div>
			<div class="tooltip tooltip-left" data-tip="Clear packets log">
				<button class="btn btn-primary btn-md" onclick={handleClearPacketsLog} disabled={packets.length === 0}>
					<IconTrash class="h-6 w-6" />
				</button>
			</div>
		</div>
		<div class="flex items-center gap-2">
			<div class="tooltip tooltip-left" data-tip="Load packets log from file">
				<label for="upload" class="btn btn-primary btn-md">
					<IconLoad class="h-6 w-6" />
				</label>
				<input bind:files id="upload" type="file" class="hidden" />
			</div>
			<div class="tooltip tooltip-left" data-tip="Save packets log to file">
				<button
					class="btn btn-primary btn-md"
					disabled={packets.length === 0}
					onclick={() => downloadPacketAsJson(packets, 'genius-packets')}
				>
					<IconSave class="h-6 w-6" />
				</button>
			</div>
		</div>
	{/snippet}

	{#if packets.length > 0}
			<div class="divider mt-0 mb-1"></div>
		{/if}

		{#each packets as packet, idx}
			<GeniusPacket
				{packet}
				showMeta={vizSettings.showMetadata}
				showDetails={vizSettings.showDetails}
				expanded={expandedPackets.has(packet.id)}
				onToggle={() => toggleExpand(packet.id)}
			/>
		{/each}

		<div class="divider mt-1 mb-2"></div>
		{#if connection === 'disabled'}
			<div class="alert alert-info shadow-lg" data-testid="logger-disabled">
				<Info class="h-6 w-6 shrink-0" />
				<span>
					WebSocket Logger is disabled. Please enable it in the <a class="link" href="/gateway/wslogger">WebSocket Logger settings</a> to receive packets. You can still import packets from a file to visualize/analyze them.
				</span>
			</div>
		{:else if connection === 'reconnecting'}
			<div class="alert alert-warning shadow-lg" data-testid="logger-reconnecting">
				<IconPlugOff class="h-6 w-6 shrink-0" />
				<span>
					No connection to the WebSocket Logger - trying again. Packets received meanwhile are
					not shown.
				</span>
			</div>
		{:else if connection === 'connecting'}
			<Spinner text="Connecting to the WebSocket Logger..." />
		{:else}
			<Spinner text="Waiting for packets..." />
		{/if}
</SettingsCard>
