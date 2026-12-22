<script lang="ts">
	import type { PageData } from './$types';
	import { goto } from '$app/navigation';
	import { modals } from 'svelte-modals';
	import { slide, fade } from 'svelte/transition';
	import { cubicOut } from 'svelte/easing';
	import { user } from '$lib/stores/user';
	import { notifications } from '$lib/components/toasts/notifications';
	import type { AlarmLines, AlarmLine } from '$lib/types/models';
	import { AlarmLineAcquisition } from '$lib/types/enums';
	import { geniusDevices } from '$lib/stores/geniusDevices.svelte';
	import { cc1101Status } from '$lib/stores/cc1101.svelte';
	import { jsonDateReviver, downloadObjectAsJson } from '$lib/utils/misc';
	import { onMount, onDestroy } from 'svelte';
	import { socket } from '$lib/stores/socket';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import InfoDialog from '$lib/components/InfoDialog.svelte';
	import { escapeHtml } from '$lib/genius/entityRename';
	import { homeAssistantCutOff, cutOffWarning, tellNotInformed } from '$lib/genius/haCutOff';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import EditAlarmLine from './EditAlarmLine.svelte';
	import AdoptAlarmLine from '$lib/components/genius/AdoptAlarmLine.svelte';
	import { ADOPTION_EVENT, type AdoptionEvent } from '$lib/genius/adoption';
	import Adopt from '~icons/tabler/home-plus';
	import Spinner from '$lib/components/Spinner.svelte';
	import Delete from '~icons/tabler/trash';
	import Forget from '~icons/tabler/eraser';
	import Add from '~icons/tabler/circle-plus';
	import Edit from '~icons/tabler/pencil';
	import Ring from '~icons/tabler/topology-ring-2';
	import Cancel from '~icons/tabler/x';
	import Check from '~icons/tabler/check';
	import Save from '~icons/tabler/device-floppy';
	import Load from '~icons/tabler/folder-open';
	import LineTestStart from '~icons/tabler/location';
	import LineTestStop from '~icons/tabler/location-off';
	import Flame from '~icons/tabler/flame-filled';
	import FlameOff from '~icons/tabler/flame-off';
	import Commission from '~icons/tabler/layout-grid-add';
	import Manual from '~icons/tabler/forms';
	import Automatic from '~icons/tabler/access-point';
	import Microphone from '~icons/tabler/microphone';
	import Radar from '~icons/tabler/radar';
	import SpinnerSmall from '$lib/components/SpinnerSmall.svelte';
	import {
		resolveLineSetting,
		lineSettingClass,
		detectorLineBadge,
		lineMismatchWarningHtml,
		collectivePairings
	} from '$lib/genius/line';
	import Link from '~icons/tabler/link';

	interface Props {
		data: PageData;
	}

	let { data }: Props = $props();

	$effect(() => {
		if (!$user.admin) goto('/');
	});

	let alarmLines: AlarmLines = $state({ lines: [] });
	let alarmLinesLoaded = $state(false);

	// Registered lines are the lines of the gateway. The others were heard on the radio, created or
	// imported: listed below, without actions, until they are adopted.
	let registeredCount = $derived(alarmLines.lines.filter((line) => line.registered).length);
	let notRegistered = $derived(alarmLines.lines.filter((line) => !line.registered));

	let activeActions = $state({
		lineTestStart: [] as boolean[],
		lineTestStop: [] as boolean[],
		fireAlarmStart: [] as boolean[],
		fireAlarmStop: [] as boolean[],
		commissioningStart: [] as boolean[]
	});

	// The column needs detectors with a radio module: their alarm line is known from a
	// readout, a range test or - for every module, old ones included - from their radio
	// packets. Avoid hiding it before devices have loaded; default to showing it.
	let hasXSeriesHardware = $derived(
		!geniusDevices.isLoaded || geniusDevices.devices.some((d) => (d.radioModule?.sn ?? 0) > 0)
	);

	// Desktop row grid template (≥ md). Icon/button columns get a fixed pixel
	// width sized to their unwrapped content so they never wrap needlessly;
	// Name/Smoke Detectors get the (shrinkable) leftover space via minmax(0, Nfr).
	// Fixed px + fr tracks (never max-content/auto) keep every row's columns
	// aligned, since each row renders its own independent grid.
	let gridColsClass = $derived(
		hasXSeriesHardware
			? 'grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_104px_52px_172px_68px]'
			: 'grid-cols-[minmax(0,1fr)_104px_52px_172px_68px]'
	);

	let isActionActive = $derived(
		activeActions.lineTestStart.some((active) => active) ||
			activeActions.lineTestStop.some((active) => active) ||
			activeActions.fireAlarmStart.some((active) => active) ||
			activeActions.fireAlarmStop.some((active) => active) ||
			activeActions.commissioningStart.some((active) => active)
	);

	// Line test, fire alarm and commissioning are sent over the radio: not offered while one of them
	// is under way, and not while the radio is switched off (the banner below the top bar says why).
	let sendDisabled = $derived(isActionActive || cc1101Status.off);

	// Collective alarm (line setting H.x): which alarm lines a collective alarm crosses between
	let pairings = $derived(collectivePairings(alarmLines.lines, geniusDevices.devices));

	function resetActiveActions() {
		activeActions.lineTestStart.fill(false);
		activeActions.lineTestStop.fill(false);
		activeActions.fireAlarmStart.fill(false);
		activeActions.fireAlarmStop.fill(false);
		activeActions.commissioningStart.fill(false);
	}

	type NewAlarmLineEvent = {
		newAlarmLineId: number;
	};

	let stopAdoptionEvents: (() => void) | undefined;

	type AlarmLineActionStartedEvent = {
		lineId: number;
		action: string;
	};

	type AlarmLineActionFinishedEvent = {
		timedOut: boolean;
	};

	function setActiveAction(lineId: number, action: string) {
		const index = alarmLines.lines.findIndex((line) => line.id === lineId);
		if (index === -1) return;
		switch (action) {
			case 'line-test-start':
				activeActions.lineTestStart[index] = true;
				break;
			case 'line-test-stop':
				activeActions.lineTestStop[index] = true;
				break;
			case 'fire-alarm-start':
				activeActions.fireAlarmStart[index] = true;
				break;
			case 'fire-alarm-stop':
				activeActions.fireAlarmStop[index] = true;
				break;
			case 'commissioning-start':
				activeActions.commissioningStart[index] = true;
				break;
		}
	}

	onMount(() => {
		// Event that signals that an alarm line was heard for the first time (it is not registered)
		socket.on<NewAlarmLineEvent>('new-alarm-line', (data) => {
			getAlarmLines(); // Reload alarm lines
			notifications.info('An alarm line was heard. It is listed as not registered.', 3000);
		});

		// A line was adopted - here or in another window
		stopAdoptionEvents = socket.on<AdoptionEvent>(ADOPTION_EVENT, (event) => {
			if (event.state === 'adopted') getAlarmLines();
		});

		// Event that signals an action has been started (from any trigger source:
		// Web UI click, HA button, or MQTT subscription). Idempotent with the
		// eager flag set in the click handlers.
		socket.on('alarm-line-action-started', (data: AlarmLineActionStartedEvent) => {
			setActiveAction(data.lineId, data.action);
		});

		// Event that signals an action has been finished
		socket.on('alarm-line-action-finished', (data: AlarmLineActionFinishedEvent) => {
			// Reset the active action flags
			resetActiveActions();
			// Notify the user
			if (data.timedOut) {
				notifications.error(`The triggered action timed out.`, 5000);
			} else {
				notifications.success(`The triggered action finished successfully.`, 3000);
			}
		});
	});

	onDestroy(() => {
		stopAdoptionEvents?.();
		socket.off('new-alarm-line');
		socket.off('alarm-line-action-started');
		socket.off('alarm-line-action-finished');
	});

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
			alarmLinesLoaded = true;
		} catch (error) {
			console.error('Error:', error);
		}
		return;
	}

	/**
	 * `removed`: the lines this change removes, by name - Home Assistant is told over MQTT that they
	 * are gone. `warned`: the user was told before that it cannot be informed right now.
	 */
	async function postAlarmLines(
		lines: AlarmLines,
		opts: { suppressNotifications?: boolean; removed?: string[]; warned?: boolean } = {}
	): Promise<boolean> {
		try {
			const response = await fetch('/rest/alarm-lines', {
				method: 'POST',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				},
				body: JSON.stringify(lines)
			});

			if (response.status == 200) {
				if (!opts.suppressNotifications)
					notifications.success('Alarm lines updated.', 3000);
				// The answer is the list of lines - plus "haInformed": false if lines were removed
				// while Home Assistant could not be told. That is no part of the list (it must not
				// end up in an exported file).
				const answer = JSON.parse(await response.text(), jsonDateReviver);
				const informed = answer.haInformed !== false;
				delete answer.haInformed;
				alarmLines = answer;
				if (!informed && !opts.warned && opts.removed?.length) {
					tellNotInformed('alarm line', opts.removed, alarmLines.lines.length);
				}
				return true;
			} else {
				if (!opts.suppressNotifications)
					notifications.error('Updating alarm lines failed.', 3000);
				return false;
			}
		} catch (error) {
			console.error('Error:', error);
			if (!opts.suppressNotifications)
				notifications.error('Updating alarm lines failed.', 3000);
			return false;
		}
	}

	async function postAlarmLineAction(lineId: number, action: string): Promise<boolean> {
		let failed: boolean = true;

		try {
			const response = await fetch('/rest/alarm-lines/do', {
				method: 'POST',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				},
				body: JSON.stringify({
					lineId: lineId,
					action: action
				})
			});

			if (response.status == 200) {
				let data = await response.json();
				if ('success' in data && data.success === true) {
					failed = false;
				}
			}
		} catch (error) {
			console.error('Error:', error);
		}

		return !failed;
	}

	/** Adopt a line that is not registered (see lib/genius/adoption.ts) */
	function handleAdopt(line: AlarmLine) {
		modals.open(AdoptAlarmLine, {
			lineId: line.id,
			lineName: line.name,
			onClosed: () => getAlarmLines()
		});
	}

	/** Take a line that is not registered off the list. Home Assistant never knew it. */
	function confirmForget(line: AlarmLine) {
		modals.open(ConfirmDialog, {
			title: 'Forget alarm line',
			message:
				'Take the alarm line "' +
				escapeHtml(line.name) +
				' (' +
				line.id +
				')" off the list?<br /><br />It is listed again when the gateway hears it.',
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Yes', icon: Check }
			},
			onConfirm: () => {
				alarmLines.lines = alarmLines.lines.filter((l) => l.id !== line.id);
				modals.close();
				postAlarmLines(alarmLines);
			}
		});
	}

	async function confirmDelete(index: number) {
		const line = alarmLines.lines[index];
		// Home Assistant is told over MQTT that the line is gone - say so if it cannot be told now
		const cutOff = await homeAssistantCutOff();
		modals.open(ConfirmDialog, {
			title: 'Confirm deletion',
			message:
				'Are you sure you want to delete the alarm line "' +
				escapeHtml(line.name) +
				' (' +
				line.id +
				')"?' +
				(cutOff ? cutOffWarning('alarm line', [line.name], alarmLines.lines.length - 1) : ''),
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Yes', icon: Check }
			},
			onConfirm: () => {
				alarmLines.lines = alarmLines.lines.filter((l) => l.id !== line.id);
				modals.close();
				postAlarmLines(alarmLines, { removed: [line.name], warned: cutOff });
			}
		});
	}

	function handleEdit(index: number) {
		modals.open(EditAlarmLine, {
			title: 'Edit alarm line',
			titleIcon: Edit,
			alarmLine: $state.snapshot(alarmLines.lines[index]), // Deep copy
			existingAlarmLines: alarmLines.lines,
			onSaveAlarmLine: (editedAlarmLine: AlarmLine) => {
				alarmLines.lines[index] = editedAlarmLine;
				modals.close();
				postAlarmLines(alarmLines);
			}
		});
	}

	function handleNewAlarmLine() {
		modals.open(EditAlarmLine, {
			title: 'Add alarm line',
			titleIcon: Add,
			existingAlarmLines: alarmLines.lines,
			onSaveAlarmLine: async (newAlarmLine: AlarmLine) => {
				alarmLines.lines = [...alarmLines.lines, newAlarmLine];
				modals.close();
				// A new line is not registered: go on with its adoption
				if (await postAlarmLines(alarmLines)) {
					const added = alarmLines.lines.find((line) => line.id === newAlarmLine.id);
					if (added && !added.registered) handleAdopt(added);
				}
			}
		});
	}

	function handleLineTestStart(index: number) {
		modals.open(ConfirmDialog, {
			title: 'Confirm line test',
			message:
				'Are you sure you want to trigger a line test for the alarm line "' +
				alarmLines.lines[index].name +
				' (' +
				alarmLines.lines[index].id +
				')"?' +
				lineMismatchWarningHtml(resolveLineSetting(alarmLines.lines[index], geniusDevices.devices)),
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Yes', icon: Check }
			},
			onConfirm: async () => {
				modals.close();
				activeActions.lineTestStart[index] = true;
				const success = await postAlarmLineAction(alarmLines.lines[index].id, 'line-test-start');
				if (success) {
					notifications.success('Triggered line test start.', 3000);
				} else {
					activeActions.lineTestStart[index] = false;
					notifications.error('Failed to trigger line test start.', 3000);
				}
			}
		});
	}

	async function handleLineTestStop(index: number) {
		activeActions.lineTestStop[index] = true;
		const success = await postAlarmLineAction(alarmLines.lines[index].id, 'line-test-stop');
		if (success) {
			notifications.success('Triggered line test stop.', 3000);
		} else {
			activeActions.lineTestStop[index] = false;
			notifications.error('Failed to trigger line test stop.', 3000);
		}
	}

	function handleFireAlarmStart(index: number) {
		modals.open(ConfirmDialog, {
			title: 'Confirm fire alarm',
			message:
				'Are you sure you want to trigger a fire alarm for alarm line "' +
				alarmLines.lines[index].name +
				'" with ID ' +
				alarmLines.lines[index].id +
				'?<br /><span class="text-error">Note: Genius Gateway will ignore any self triggered fire alarm.</span>' +
				lineMismatchWarningHtml(resolveLineSetting(alarmLines.lines[index], geniusDevices.devices)),
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Yes', icon: Check }
			},
			onConfirm: async () => {
				modals.close();
				activeActions.fireAlarmStart[index] = true;
				const success = await postAlarmLineAction(alarmLines.lines[index].id, 'fire-alarm-start');
				if (success) {
					notifications.success('Triggered fire alarm.', 3000);
				} else {
					activeActions.fireAlarmStart[index] = false;
					notifications.error('Failed to trigger fire alarm.', 3000);
				}
			}
		});
	}

	async function handleFireAlarmStop(index: number) {
		activeActions.fireAlarmStop[index] = true;
		const success = await postAlarmLineAction(alarmLines.lines[index].id, 'fire-alarm-stop');
		if (success) {
			notifications.success('Stopped fire alarm.', 3000);
		} else {
			activeActions.fireAlarmStop[index] = false;
			notifications.error('Failed to stop fire alarm.', 3000);
		}
	}

	function handleCommissioningStart(index: number) {
		modals.open(ConfirmDialog, {
			title: 'Confirm commissioning',
			message:
				'Start commissioning for alarm line <strong>' +
				alarmLines.lines[index].name +
				'</strong> to add or re-enrol detectors?' +
				'<p class="pt-2">This puts all smoke detectors already on this line into ' +
				'commissioning mode for ~15 minutes (triple-tone and green blinking every 8 seconds).</p>' +
				lineMismatchWarningHtml(resolveLineSetting(alarmLines.lines[index], geniusDevices.devices)),
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Yes', icon: Check }
			},
			onConfirm: async () => {
				modals.close();
				activeActions.commissioningStart[index] = true;
				const success = await postAlarmLineAction(
					alarmLines.lines[index].id,
					'commissioning-start'
				);
				if (success) {
					notifications.success('Started commissioning.', 3000);
				} else {
					activeActions.commissioningStart[index] = false;
					notifications.error('Failed to start commissioning.', 3000);
				}
			}
		});
	}

	function isValidAlarmLines(data: unknown): data is AlarmLines {
		if (!data || !Array.isArray((data as AlarmLines).lines)) return false;
		return (data as AlarmLines).lines.every(
			(l) =>
				typeof l.id === 'number' &&
				typeof l.name === 'string' &&
				typeof l.acquisition === 'number' &&
				(l.created instanceof Date || typeof l.created === 'string')
		);
	}

	/**
	 * A file holds the alarm lines of a gateway - the registered ones - and replaces them. The lines
	 * the gateway only lists are no part of that: they are not in a file it writes, and they stay
	 * when a file is loaded.
	 */
	function linesForFile(): AlarmLines {
		return { ...alarmLines, lines: alarmLines.lines.filter((line) => line.registered) };
	}

	/** Replace the alarm lines of the gateway by those of a file. */
	async function importAlarmLines(fromFile: AlarmLines, removed: string[] = [], warned = false) {
		const inFile = new Set(fromFile.lines.map((line) => line.id >>> 0));
		const listed = alarmLines.lines.filter((line) => !line.registered && !inFile.has(line.id >>> 0));
		const ok = await postAlarmLines(
			{ ...fromFile, lines: [...fromFile.lines, ...listed] },
			{ suppressNotifications: true, removed, warned }
		);
		if (ok) {
			const toAdopt = alarmLines.lines.filter(
				(line) => !line.registered && inFile.has(line.id >>> 0)
			).length;
			notifications.success(
				toAdopt > 0
					? `Alarm lines imported. ${toAdopt} of them ${toAdopt === 1 ? 'is' : 'are'} not registered.`
					: 'Alarm lines imported.',
				toAdopt > 0 ? 6000 : 3000
			);
		} else {
			await getAlarmLines();
			modals.open(InfoDialog, {
				title: 'Import failed',
				message: 'The file could not be imported. Please try exporting a fresh backup.',
				variant: 'error',
				onDismiss: () => modals.close()
			});
		}
	}

	/**
	 * A file replaces all alarm lines of the gateway at once: say what goes before it does. Asked
	 * whenever the gateway has registered alarm lines - a wrong file would remove every one of
	 * them, and with it its device in Home Assistant.
	 */
	async function confirmImport(fromFile: AlarmLines) {
		const inFile = new Map(fromFile.lines.map((l) => [l.id >>> 0, l]));
		const own = alarmLines.lines.filter((l) => l.registered);
		const removed = own.filter((l) => !inFile.has(l.id >>> 0));
		// Home Assistant is told over MQTT that a line is gone - say so if it cannot be told now
		const cutOff = removed.length > 0 && (await homeAssistantCutOff());
		const renamed = own.filter(
			(l) => inFile.has(l.id >>> 0) && inFile.get(l.id >>> 0)!.name !== l.name
		);
		const lines = (n: number) => `${n} alarm line${n === 1 ? '' : 's'}`;
		const list = (items: string[]) => '<ul>' + items.map((i) => '<li>' + i + '</li>').join('') + '</ul>';

		let message =
			`The file holds ${lines(fromFile.lines.length)}. They replace the ` +
			`${lines(own.length)} of the gateway.`;
		if (removed.length > 0) {
			message +=
				'<br><br><strong>Removed</strong> - not in the file:' +
				list(removed.map((l) => `${escapeHtml(l.name)} (${l.id >>> 0})`));
		}
		if (renamed.length > 0) {
			message +=
				(removed.length > 0 ? '' : '<br><br>') +
				'<strong>Renamed:</strong>' +
				list(
					renamed.map(
						(l) =>
							`${escapeHtml(l.name)} &rarr; ${escapeHtml(inFile.get(l.id >>> 0)!.name)} (${l.id >>> 0})`
					)
				);
		}
		if (removed.length === 0 && renamed.length === 0) {
			message += '<br><br>No alarm line of the gateway is removed or renamed.';
		}
		// A file does not make a line one of the gateway
		const registered = new Set(own.map((l) => l.id >>> 0));
		const toAdopt = fromFile.lines.filter((l) => !registered.has(l.id >>> 0));
		if (toAdopt.length > 0) {
			message +=
				(removed.length > 0 || renamed.length > 0 ? '' : '<br><br>') +
				'<strong>Not registered</strong> - to be adopted before the gateway sends for them:' +
				list(toAdopt.map((l) => `${escapeHtml(l.name)} (${l.id >>> 0})`));
		}
		if (cutOff) {
			message += cutOffWarning(
				'alarm line',
				removed.map((l) => l.name),
				fromFile.lines.length
			);
		}

		modals.open(ConfirmDialog, {
			title: 'Replace alarm lines?',
			message,
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Replace', icon: Check }
			},
			onConfirm: async () => {
				modals.close();
				await importAlarmLines(
					fromFile,
					removed.map((l) => l.name),
					cutOff
				);
			}
		});
	}

	let files = $state<FileList | undefined>(undefined);
	let fileInput = $state<HTMLInputElement | undefined>(undefined);

	$effect(() => {
		if (!files) return;
		// Note that `files` is of type `FileList`, not an Array:
		// https://developer.mozilla.org/en-US/docs/Web/API/FileList
		const reader = new FileReader();
		let cancelled = false;

		reader.onload = async () => {
			if (cancelled) return;
			const fileContent = reader.result as string;
			try {
				const parsedData = JSON.parse(fileContent, jsonDateReviver);
				if (!isValidAlarmLines(parsedData)) {
					notifications.error('Invalid alarm lines format.', 3000);
				} else if (alarmLines.lines.some((line) => line.registered)) {
					await confirmImport(parsedData);
				} else {
					await importAlarmLines(parsedData);
				}
			} catch (error) {
				console.error('Error parsing file:', error);
				notifications.error('Error parsing file.', 3000);
			}

			// Reset files and clear input value to allow re-selection of the same file
			files = undefined;
			if (fileInput) fileInput.value = '';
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
		// Without this, onload/onerror would touch destroyed component state.
		return () => {
			cancelled = true;
			reader.onload = null;
			reader.onerror = null;
			if (reader.readyState === FileReader.LOADING) reader.abort();
		};
	});
</script>

{#snippet sourceIcon(line: AlarmLine, iconClass: string, wrapClass: string)}
	{#if line.acquisition === AlarmLineAcquisition.Manual}
		<div class="tooltip tooltip-top {wrapClass}" data-tip="Manually added alarm line">
			<Manual class={iconClass} />
		</div>
	{:else if line.acquisition === AlarmLineAcquisition.GeniusPacket}
		<div class="tooltip tooltip-top {wrapClass}" data-tip="Alarm line heard on the radio">
			<Automatic class={iconClass} />
		</div>
	{:else if line.acquisition === AlarmLineAcquisition.Acoustic}
		<div class="tooltip tooltip-top {wrapClass}" data-tip="Alarm line discovered via acoustic device readout">
			<Microphone class={iconClass} />
		</div>
	{:else if line.acquisition === AlarmLineAcquisition.SignalProbe}
		<div class="tooltip tooltip-top {wrapClass}" data-tip="Alarm line discovered via signal probe">
			<Radar class={iconClass} />
		</div>
	{/if}
{/snippet}

{#snippet lineSetting(line: AlarmLine, testId: string)}
	{@const ls = resolveLineSetting(line, geniusDevices.devices)}
	<div class="tooltip tooltip-top flex items-center" data-tip={ls.tooltip}>
		<span class="{lineSettingClass(ls)} whitespace-nowrap" data-testid={testId}>{ls.label}</span>
	</div>
{/snippet}

{#if $user.admin}
	<div class="mx-0 my-1 flex flex-col space-y-4 sm:mx-8 sm:my-8">
		<SettingsCard collapsible={false} maxwidth="max-w-4xl">
			{#snippet icon()}
				<Ring class="h-6 w-6" />
			{/snippet}
			{#snippet title()}
				<span>Alarm Lines</span>
			{/snippet}
			{#snippet actions()}
				<div class="tooltip tooltip-bottom" data-tip="Add alarm line">
					<button
						class="btn btn-primary btn-md"
						aria-label="Add alarm line"
						disabled={!alarmLinesLoaded}
						onclick={handleNewAlarmLine}
					>
						<Add class="h-6 w-6" />
					</button>
				</div>
				<div class="tooltip tooltip-bottom" data-tip="Load alarm lines from file">
					<label
						for="upload"
						class="btn btn-primary btn-md"
						class:btn-disabled={!alarmLinesLoaded}
						aria-label="Load alarm lines from file"
					>
						<Load class="h-6 w-6" />
					</label>
					<input
						bind:files
						bind:this={fileInput}
						id="upload"
						type="file"
						class="hidden"
						disabled={!alarmLinesLoaded}
					/>
				</div>
				<div class="tooltip tooltip-left" data-tip="Save alarm lines to file">
					<button
						class="btn btn-primary btn-md"
						aria-label="Save alarm lines to file"
						disabled={!alarmLinesLoaded}
						onclick={() => downloadObjectAsJson(linesForFile(), 'genius-alarm-lines')}
					>
						<Save class="h-6 w-6" />
					</button>
				</div>
			{/snippet}
			{#await getAlarmLines()}
				<Spinner />
			{:then nothing}
				{#if registeredCount === 0}
					<div class="divider my-0"></div>
					<div class="flex flex-col items-center justify-center p-4 text-sm text-gray-500" data-testid="no-registered-lines">
						<p class="mb-4 font-semibold">No alarm lines registered yet.</p>
						<p class="mx-20 text-center">
							{#if notRegistered.length > 0}
								Adopt one of the alarm lines below, or click the "+" button to add an alarm line by its ID.
							{:else}
								The alarm lines the gateway hears are listed here. Click the "+" button to add an alarm line
								by its ID.
							{/if}
						</p>
						<p class="mx-20 mt-2 text-center">
							<a class="link" href="/gateway/radio-survey?discover=1" data-testid="find-smoke-detectors"
								><Radar class="inline h-4 w-4 align-text-bottom" /> Find smoke detectors</a
							>
							shows the smoke detectors in range and their alarm lines.
						</p>
					</div>
				{:else}
					<div transition:slide|local={{ duration: 300, easing: cubicOut }}>
						<!-- Mobile cards (< md) -->
						<div class="md:hidden space-y-2">
							{#each alarmLines.lines as line, index}
								{#if line.registered}
									<div class="rounded-box bg-base-100 p-3 flex flex-col gap-1.5">
										<!-- Row 1: name · id · acquisition icon (id+icon wrap below name as a unit) -->
										<div class="flex flex-wrap items-center gap-x-2 gap-y-0.5">
											<span
												class="h-3 w-3 shrink-0 rounded-full"
												style="background-color: {line.color ?? 'transparent'}"
												data-testid="line-colour"
											></span>
											<span class="text-lg font-bold truncate min-w-0">{line.name}</span>
											<div class="flex items-center gap-2 shrink-0">
												<span class="text-base leading-none text-base-content/40 shrink-0">#{line.id}</span>
												{#if geniusDevices.isLoaded}
													{@const ls = resolveLineSetting(line, geniusDevices.devices)}
													<div class="tooltip tooltip-top flex items-center" data-tip={ls.tooltip}>
														{#if ls.mismatched.length > 0}<span class="indicator"
															><span
																class="indicator-item badge badge-neutral badge-xs h-4 min-w-4 rounded-full px-1 text-[10px]"
																data-testid="line-setting-count">{ls.mismatched.length}</span
															><span class="{lineSettingClass(ls)} whitespace-nowrap" data-testid="line-setting-mobile">{ls.label}</span></span
														>{:else}<span class="{lineSettingClass(ls)} whitespace-nowrap" data-testid="line-setting-mobile">{ls.label}</span>{/if}
													</div>
													{@const cp = pairings.get(line.id)}
													{#if cp}
														<div class="tooltip tooltip-top flex items-center" data-tip={cp.tooltip}>
															<span
																class="flex items-center gap-0.5 text-xs whitespace-nowrap text-base-content/60"
																data-testid="line-pairing-mobile"><Link class="h-3 w-3" />{cp.short}</span
															>
														</div>
													{/if}
												{/if}
												{@render sourceIcon(line, 'block flex-shrink-0 h-6 w-6 text-base-content/50', 'flex items-center')}
											</div>
										</div>
										{#if hasXSeriesHardware}
											<!-- Row 2: smoke detector locations -->
											<div class="text-base-content/70" transition:slide|local={{ duration: 200, easing: cubicOut }}>
												{#if !geniusDevices.isLoaded}
													<SpinnerSmall />
												{:else}
													{@const lineDevices = geniusDevices.devices.filter((d) => d.radioModule.lineId === line.id)}
													{@const ls = resolveLineSetting(line, geniusDevices.devices)}
													{#if lineDevices.length > 0}
														{#each lineDevices as d, i}{d.location}{#if detectorLineBadge(ls, d)}{@const b = detectorLineBadge(ls, d)}<span class="{b?.cls} relative -top-px ml-1 align-middle" data-testid="detector-line-badge">{b?.text}</span>{/if}{#if i < lineDevices.length - 1}{', '}{/if}{/each}
													{:else}
														<span class="inline-flex items-center gap-1">
															<span class="italic text-base-content/40">No devices</span>
															<InfoPopover label="About smoke detector assignment">
																<p>
																	A smoke detector appears here once its alarm line is known: from
																	an acoustic readout or a range test (<em>FM Basis X</em> /
																	<em>FM Pro X</em>), or from the first radio packet the gateway
																	receives from it (every radio module).
																</p>
															</InfoPopover>
														</span>
													{/if}
												{/if}
											</div>
										{/if}
										<!-- Row 3: action buttons -->
										<div
											class="flex flex-wrap items-center gap-x-0.5 gap-y-1 border-t border-base-200 pt-1.5"
										>
											<!-- Group: Commissioning -->
											{#if !activeActions.commissioningStart[index]}
												<button
													class="btn btn-ghost btn-sm"
													aria-label="Start commissioning"
													onclick={() => {
														(document.activeElement as HTMLElement)?.blur();
														handleCommissioningStart(index);
													}}
													disabled={sendDisabled}
												>
													<Commission class="h-6 w-6" />
												</button>
											{:else}
												<span class="btn btn-ghost btn-sm pointer-events-none">
													<SpinnerSmall />
												</span>
											{/if}
											<!-- Group: Line test start / stop -->
											<div class="flex items-center">
												<div class="w-px self-stretch bg-base-content/10"></div>
												{#if !activeActions.lineTestStart[index]}
													<button
														class="btn btn-ghost btn-sm"
														aria-label="Start line test"
														onclick={() => {
															(document.activeElement as HTMLElement)?.blur();
															handleLineTestStart(index);
														}}
														disabled={sendDisabled}
													>
														<LineTestStart class="h-6 w-6" />
													</button>
												{:else}
													<span class="btn btn-ghost btn-sm pointer-events-none">
														<SpinnerSmall />
													</span>
												{/if}
												{#if !activeActions.lineTestStop[index]}
													<button
														class="btn btn-ghost btn-sm"
														aria-label="Stop line test"
														onclick={() => handleLineTestStop(index)}
														disabled={sendDisabled}
													>
														<LineTestStop class="h-6 w-6" />
													</button>
												{:else}
													<span class="btn btn-ghost btn-sm pointer-events-none">
														<SpinnerSmall />
													</span>
												{/if}
											</div>
											<!-- Group: Fire alarm start / stop -->
											<div class="flex items-center">
												<div class="w-px self-stretch bg-base-content/10"></div>
												{#if !activeActions.fireAlarmStart[index]}
													<button
														class="btn btn-ghost btn-sm"
														aria-label="Trigger fire alarm"
														onclick={() => {
															(document.activeElement as HTMLElement)?.blur();
															handleFireAlarmStart(index);
														}}
														disabled={sendDisabled}
													>
														<Flame class="h-5 w-5 {!isActionActive ? 'text-error' : ''}" />
													</button>
												{:else}
													<span class="btn btn-ghost btn-sm pointer-events-none">
														<SpinnerSmall />
													</span>
												{/if}
												{#if !activeActions.fireAlarmStop[index]}
													<button
														class="btn btn-ghost btn-sm"
														aria-label="Stop fire alarm"
														onclick={() => handleFireAlarmStop(index)}
														disabled={sendDisabled}
													>
														<FlameOff class="h-6 w-6" />
													</button>
												{:else}
													<span class="btn btn-ghost btn-sm pointer-events-none">
														<SpinnerSmall />
													</span>
												{/if}
											</div>
											<!-- Group: Manage (Edit / Delete) -->
											<div class="ml-auto flex items-center gap-0.5">
												<button
													class="btn btn-ghost btn-sm"
													aria-label="Edit alarm line"
													onclick={() => {
														(document.activeElement as HTMLElement)?.blur();
														handleEdit(index);
													}}
												>
													<Edit class="h-6 w-6" />
												</button>
												<button
													class="btn btn-ghost btn-sm"
													aria-label="Delete alarm line"
													onclick={() => {
														(document.activeElement as HTMLElement)?.blur();
														confirmDelete(index);
													}}
												>
													<Delete class="text-error h-6 w-6" />
												</button>
											</div>
										</div>
									</div>
								{/if}
							{/each}
						</div>
						<!-- Desktop grid (>= md) -->
						<div class="hidden md:block">
							<!-- Header row -->
							<div
								class="grid {gridColsClass} gap-x-3 items-center border-b border-base-content/5 px-3 py-3 text-sm font-semibold text-base-content/60"
							>
								<div class="text-left">Name</div>
								{#if hasXSeriesHardware}
									<div class="text-left" transition:fade={{ duration: 150 }}>
										Smoke
										<span class="whitespace-nowrap">
											Detectors <InfoPopover class="align-middle" label="About smoke detector assignment">
												<p>
													A smoke detector appears here once its alarm line is known: from an
													acoustic readout or a range test (<em>FM Basis X</em> / <em>FM Pro X</em>),
													or from the first radio packet the gateway receives from it (every radio
													module).
												</p>
											</InfoPopover>
										</span>
									</div>
								{/if}
								<div class="text-center whitespace-nowrap">
									<span>
										Line Setting
										<InfoPopover class="align-middle" label="About the line setting">
											<p>
												The line the radio modules of this alarm line are set to with their rotary switches, for
												example <em>A.3</em> (Hekatron: <em>Linie</em>). <em>FM Basis X</em> modules are fixed to A.0.
											</p>
											<p class="mt-2">
												Line test, fire alarm and commissioning are sent for this line. Radio modules set to another
												line ignore them.
											</p>
										</InfoPopover>
									</span>
								</div>
								<div class="text-center">Source</div>
								<div class="text-center">Line Actions</div>
								<div class="text-center">Manage</div>
							</div>
							<!-- Rows -->
							<div class="divide-y divide-base-content/5">
								{#each alarmLines.lines as line, index}
									{#if line.registered}
										<div class="grid {gridColsClass} gap-x-3 items-center px-3 py-3 text-sm">
											<div class="flex min-w-0 items-start gap-2 text-left">
												<span
													class="mt-1 h-3 w-3 shrink-0 rounded-full"
													style="background-color: {line.color ?? 'transparent'}"
													data-testid="line-colour"
												></span>
												<div class="min-w-0 break-words">
													<div>{line.name}</div>
													<div class="text-xs text-base-content/50">#{line.id}</div>
												</div>
											</div>
											{#if hasXSeriesHardware}
												<div class="min-w-0 break-words text-left" transition:fade={{ duration: 150 }}>
													{#if !geniusDevices.isLoaded}
														<div class="flex justify-center"><SpinnerSmall /></div>
													{:else}
														{@const lineDevices = geniusDevices.devices.filter((d) => d.radioModule.lineId === line.id)}
														{@const ls = resolveLineSetting(line, geniusDevices.devices)}
														{#if lineDevices.length > 0}
															<span>{#each lineDevices as d, i}{d.location}{#if detectorLineBadge(ls, d)}{@const b = detectorLineBadge(ls, d)}<span class="{b?.cls} relative -top-px ml-1 align-middle" data-testid="detector-line-badge">{b?.text}</span>{/if}{#if i < lineDevices.length - 1}{', '}{/if}{/each}</span>
														{:else}
															<span class="flex justify-center">-</span>
														{/if}
													{/if}
												</div>
											{/if}
											<div class="flex flex-col items-center justify-center gap-0.5">
												{#if !geniusDevices.isLoaded}
													<SpinnerSmall />
												{:else}
													{@const ls = resolveLineSetting(line, geniusDevices.devices)}
													<div class="tooltip tooltip-top" data-tip={ls.tooltip}>
														{#if ls.mismatched.length > 0}<span class="indicator"
															><span
																class="indicator-item badge badge-neutral badge-xs h-4 min-w-4 rounded-full px-1 text-[10px]"
																data-testid="line-setting-count">{ls.mismatched.length}</span
															><span class="{lineSettingClass(ls)} whitespace-nowrap" data-testid="line-setting">{ls.label}</span></span
														>{:else}<span class="{lineSettingClass(ls)} whitespace-nowrap" data-testid="line-setting">{ls.label}</span>{/if}
													</div>
													{@const cp = pairings.get(line.id)}
													{#if cp}
														<div class="tooltip tooltip-top" data-tip={cp.tooltip}>
															<span
																class="flex items-center gap-0.5 text-xs whitespace-nowrap text-base-content/60"
																data-testid="line-pairing"><Link class="h-3 w-3" />{cp.short}</span
															>
														</div>
													{/if}
												{/if}
											</div>
											<div class="flex justify-center">
												{@render sourceIcon(line, 'h-6 w-6', '')}
											</div>
											<div class="flex flex-nowrap items-center justify-center">
												<!-- Group: Commissioning -->
												{#if !activeActions.commissioningStart[index]}
													<div class="tooltip tooltip-left" data-tip="Start commissioning">
														<button
															class="btn btn-ghost btn-circle btn-sm"
															aria-label="Start commissioning"
															onclick={() => handleCommissioningStart(index)}
															disabled={sendDisabled}
														>
															<Commission class="h-6 w-6" />
														</button>
													</div>
												{:else}
													<span class="btn btn-ghost btn-circle btn-sm pointer-events-none">
														<SpinnerSmall />
													</span>
												{/if}
												<!-- Group: Line test start / stop (divider travels with the group so it never wraps alone) -->
												<div class="flex items-center">
													<div class="w-px self-stretch bg-base-content/10"></div>
													{#if !activeActions.lineTestStart[index]}
														<div class="tooltip tooltip-left" data-tip="Start line test">
															<button
																class="btn btn-ghost btn-circle btn-sm"
																aria-label="Start line test"
																onclick={() => handleLineTestStart(index)}
																disabled={sendDisabled}
															>
																<LineTestStart class="h-6 w-6" />
															</button>
														</div>
													{:else}
														<span class="btn btn-ghost btn-circle btn-sm pointer-events-none">
															<SpinnerSmall />
														</span>
													{/if}
													{#if !activeActions.lineTestStop[index]}
														<div class="tooltip tooltip-left" data-tip="Stop line test">
															<button
																class="btn btn-ghost btn-circle btn-sm"
																aria-label="Stop line test"
																onclick={() => handleLineTestStop(index)}
																disabled={sendDisabled}
															>
																<LineTestStop class="h-6 w-6" />
															</button>
														</div>
													{:else}
														<span class="btn btn-ghost btn-circle btn-sm pointer-events-none">
															<SpinnerSmall />
														</span>
													{/if}
												</div>
												<!-- Group: Fire alarm start / stop -->
												<div class="flex items-center">
													<div class="w-px self-stretch bg-base-content/10"></div>
													{#if !activeActions.fireAlarmStart[index]}
														<div
															class="tooltip tooltip-left tooltip-error"
															data-tip="Trigger fire alarm"
														>
															<button
																class="btn btn-ghost btn-circle btn-sm"
																aria-label="Trigger fire alarm"
																onclick={() => handleFireAlarmStart(index)}
																disabled={sendDisabled}
															>
																<Flame class="h-6 w-6 {!isActionActive ? 'text-error' : ''}" />
															</button>
														</div>
													{:else}
														<span class="btn btn-ghost btn-circle btn-sm pointer-events-none">
															<SpinnerSmall />
														</span>
													{/if}
													{#if !activeActions.fireAlarmStop[index]}
														<div class="tooltip tooltip-left" data-tip="Stop fire alarm">
															<button
																class="btn btn-ghost btn-circle btn-sm"
																aria-label="Stop fire alarm"
																onclick={() => handleFireAlarmStop(index)}
																disabled={sendDisabled}
															>
																<FlameOff class="h-6 w-6" />
															</button>
														</div>
													{:else}
														<span class="btn btn-ghost btn-circle btn-sm pointer-events-none">
															<SpinnerSmall />
														</span>
													{/if}
												</div>
											</div>
											<div class="flex flex-wrap items-center justify-end gap-y-1">
												<div class="tooltip tooltip-left" data-tip="Edit alarm line">
													<button
														class="btn btn-ghost btn-circle btn-sm"
														aria-label="Edit alarm line"
														onclick={() => handleEdit(index)}
													>
														<Edit class="h-6 w-6" />
													</button>
												</div>
												<div class="tooltip tooltip-left" data-tip="Delete alarm line">
													<button
														class="btn btn-ghost btn-circle btn-sm"
														aria-label="Delete alarm line"
														onclick={() => confirmDelete(index)}
													>
														<Delete class="text-error h-6 w-6" />
													</button>
												</div>
											</div>
										</div>
									{/if}
								{/each}
							</div>
						</div>
					</div>
				{/if}
				{#if notRegistered.length > 0}
					<!-- Lines that were heard, created or imported: no actions until they are adopted -->
					<div class="mt-4" data-testid="not-registered-lines" transition:slide|local={{ duration: 300, easing: cubicOut }}>
						<div class="flex items-center gap-2 border-b border-base-content/5 px-3 py-3 text-sm font-semibold text-base-content/60">
							<span>Not registered</span>
							<span class="badge badge-neutral badge-sm" data-testid="not-registered-count">{notRegistered.length}</span>
							<InfoPopover class="align-middle" label="About alarm lines that are not registered">
								<p>
									Alarm lines the gateway heard on the radio - yours and those of other installations in
									range - and alarm lines that were created or imported.
								</p>
								<p class="mt-2">Adopt an alarm line to make it one of yours.</p>
							</InfoPopover>
						</div>
						<div>
							{#each notRegistered as line (line.id)}
								{@const lineDevices = geniusDevices.isLoaded
									? geniusDevices.devices.filter((d) => d.radioModule.lineId === line.id)
									: []}
								<div
									class="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm"
									data-testid="not-registered-line"
									data-line-id={line.id}
								>
									<span
										class="h-3 w-3 shrink-0 rounded-full"
										style="background-color: {line.color ?? 'transparent'}"
										data-testid="line-colour"
									></span>
									<div class="min-w-0 flex-1 basis-40 break-words">
										<div>{line.name}</div>
										<div class="text-xs text-base-content/50">
											#{line.id}{#if lineDevices.length > 0}
												· {lineDevices.map((d) => d.location).join(', ')}{/if}
										</div>
									</div>
									{#if geniusDevices.isLoaded}
										{@render lineSetting(line, 'line-setting-not-registered')}
									{/if}
									{@render sourceIcon(line, 'h-6 w-6 text-base-content/50', 'flex items-center')}
									<div class="ml-auto flex items-center gap-1">
										<div class="tooltip tooltip-left" data-tip="Adopt alarm line">
											<button
												class="btn btn-primary btn-square btn-sm"
												aria-label="Adopt alarm line"
												disabled={cc1101Status.off}
												onclick={() => {
													(document.activeElement as HTMLElement)?.blur();
													handleAdopt(line);
												}}
											>
												<Adopt class="h-5 w-5" />
											</button>
										</div>
										<div class="tooltip tooltip-left" data-tip="Forget alarm line">
											<button
												class="btn btn-ghost btn-circle btn-sm"
												aria-label="Forget alarm line"
												onclick={() => {
													(document.activeElement as HTMLElement)?.blur();
													confirmForget(line);
												}}
											>
												<!-- Not the trash can of a deletion: the line is only taken off the list -->
												<Forget class="text-error h-6 w-6" />
											</button>
										</div>
									</div>
								</div>
							{/each}
						</div>
					</div>
				{/if}
			{/await}
		</SettingsCard>
	</div>
{/if}

