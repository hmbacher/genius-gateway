/**
 * Adding what the radio found: a smoke detector from the serial number of its radio module, an
 * alarm line from its ID. Used by the Radio Survey page, its discovery and its details.
 */
import { modals } from 'svelte-modals';
import { notifications } from '$lib/components/toasts/notifications';
import type {
	AlarmLine,
	GeniusDevice,
	GeniusRadioModuleInfo,
	GeniusSmokeDetectorInfo
} from '$lib/types/models';
import {
	AlarmLineAcquisition,
	GeniusDeviceRegistration,
	GeniusRadioModule,
	GeniusSmokeDetector
} from '$lib/types/enums';
import EditAlarmLine from '../alarm-lines/EditAlarmLine.svelte';
import { openDeviceEditor } from './deviceSave.svelte';
import { fetchAlarmLines, postAlarmLines } from './restApi';
import Add from '~icons/tabler/circle-plus';

/** A radio module that was heard and belongs to no registered smoke detector. */
export type FoundModule = {
	sn: number;
	/** Its alarm line; 0 if not known */
	lineId: number;
	/** How well the gateway heard it, in dBm, and when (epoch seconds, 0: not known) */
	rssi?: number | null;
	rssiTime?: number;
};

/** 0: no line, 0xFFFFFFFF: every line - neither is an alarm line to add */
export function isAlarmLineId(lineId: number): boolean {
	const id = lineId >>> 0;
	return id !== 0 && id !== 0xffffffff;
}

/**
 * Open the smoke detector editor for a radio module that was heard. The serial number of the
 * smoke detector is on its label and has to be entered.
 *
 * @returns Once the editor is closed: whether the smoke detector was saved.
 */
export function openAddFoundDevice(
	found: FoundModule,
	options: { title?: string; onAdded?: () => void } = {}
): Promise<boolean> {
	const heard = found.rssi !== undefined && found.rssi !== null && found.rssi < 0;
	const device: GeniusDevice = {
		id: 0,
		smokeDetector: {
			model: GeniusSmokeDetector.GeniusPlusX,
			sn: 0,
			productionDate: new Date()
		} as GeniusSmokeDetectorInfo,
		radioModule: {
			model: GeniusRadioModule.FmBasisX,
			sn: found.sn >>> 0,
			lineId: isAlarmLineId(found.lineId) ? found.lineId >>> 0 : 0,
			...(heard
				? {
						rssi: found.rssi,
						lastRangeTest: found.rssiTime ? new Date(found.rssiTime * 1000) : new Date()
					}
				: {})
		} as GeniusRadioModuleInfo,
		location: '',
		registration: GeniusDeviceRegistration.Manual,
		isAlarming: false
	};
	return openDeviceEditor(device, {
		title: options.title ?? 'Add smoke detector',
		titleIcon: Add,
		onSaved: () => options.onAdded?.()
	});
}

/**
 * Open the alarm line editor for an alarm line that was heard. Its ID is fixed; only the name is
 * edited.
 *
 * @returns Once the editor is closed: whether the alarm line is registered now - also when it
 *          was already.
 */
export async function openAddAlarmLine(
	lineId: number,
	options: { onRegistered?: () => void } = {}
): Promise<boolean> {
	if (!isAlarmLineId(lineId)) return false;
	const alarmLines = await fetchAlarmLines();
	if (!alarmLines) {
		notifications.error('Could not load alarm lines.', 3000);
		return false;
	}
	if (alarmLines.lines.some((l) => l.id >>> 0 === lineId >>> 0)) {
		options.onRegistered?.();
		return true;
	}
	let added = false;
	await modals.open(EditAlarmLine, {
		title: 'Add alarm line',
		titleIcon: Add,
		existingAlarmLines: alarmLines.lines,
		alarmLine: {
			id: lineId >>> 0,
			name: `Line ${lineId >>> 0}`,
			created: new Date(),
			acquisition: AlarmLineAcquisition.SignalProbe
		},
		onSaveAlarmLine: async (newAlarmLine: AlarmLine) => {
			added = await postAlarmLines({ ...alarmLines, lines: [...alarmLines.lines, newAlarmLine] });
			modals.close();
			if (added) options.onRegistered?.();
		}
	});
	return added;
}
