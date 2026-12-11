<script lang="ts">
	import { onMount } from 'svelte';
	import { slide } from 'svelte/transition';
	import { cubicOut } from 'svelte/easing';
	import { modals } from 'svelte-modals';
	import { page } from '$app/state';
	import { user } from '$lib/stores/user';
	import { socket } from '$lib/stores/socket';
	import { notifications } from '$lib/components/toasts/notifications';
	import type { LogSettings, LogStatus } from '$lib/types/models';
	import { LOG_LEVELS, logLevelName } from '$lib/utils/logLevels';
	import { createDirtyState } from '$lib/utils/dirtyState.svelte';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import Spinner from '$lib/components/Spinner.svelte';
	import DirtyMarker from '$lib/components/DirtyMarker.svelte';
	import DirtyField from '$lib/components/DirtyField.svelte';
	import FieldError from '$lib/components/FieldError.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import IconSettings from '~icons/tabler/adjustments';
	import IconSave from '~icons/tabler/device-floppy';
	import IconDownload from '~icons/tabler/download';
	import IconTrash from '~icons/tabler/trash';
	import IconCancel from '~icons/tabler/x';

	type Form = Omit<LogSettings, 'max_level'>;

	const defaults: Form = {
		level: 3,
		serial_level: 3,
		file_level: 0,
		syslog_level: 0,
		syslog_host: '',
		syslog_port: 514,
		guest_level: 3
	};

	const f = createDirtyState<Form>({ ...defaults });
	let settingsLoaded = $state(false);
	/** The highest level the firmware was built with: the levels above it are not offered. */
	let maxLevel = $state(5);
	let status = $state<LogStatus | null>(null);
	let downloading = $state(false);

	const hostError = $derived(f.current.syslog_level > 0 && f.current.syslog_host.trim() === '');
	const portError = $derived(
		!Number.isInteger(f.current.syslog_port) ||
			f.current.syslog_port < 1 ||
			f.current.syslog_port > 65535
	);

	function headers(): HeadersInit {
		return {
			Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
			'Content-Type': 'application/json'
		};
	}

	function adopt(settings: LogSettings) {
		const { max_level, ...form } = settings;
		if (max_level !== undefined) maxLevel = max_level;
		f.reset(form);
	}

	async function getSettings() {
		try {
			const response = await fetch('/rest/logSettings', { headers: headers() });
			if (!response.ok) throw new Error(String(response.status));
			adopt(await response.json());
			settingsLoaded = true;
		} catch (error) {
			console.error('Error fetching log settings:', error);
		}
	}

	async function postSettings() {
		try {
			const response = await fetch('/rest/logSettings', {
				method: 'POST',
				headers: headers(),
				body: JSON.stringify({ ...f.current, syslog_host: f.current.syslog_host.trim() })
			});
			if (response.status === 200) {
				notifications.success('Log settings updated.', 3000);
				adopt(await response.json());
				getStatus();
			} else {
				notifications.error('Updating log settings failed.', 3000);
			}
		} catch (error) {
			console.error('Error:', error);
			notifications.error('Updating log settings failed.', 3000);
		}
	}

	async function getStatus() {
		try {
			const response = await fetch('/rest/log/status', { headers: headers() });
			if (response.ok) status = (await response.json()) as LogStatus;
		} catch (error) {
			console.error('Error fetching the log status:', error);
		}
	}

	async function downloadFiles() {
		downloading = true;
		try {
			const response = await fetch('/rest/log/file', { headers: headers() });
			if (!response.ok) throw new Error(String(response.status));
			const url = URL.createObjectURL(await response.blob());
			const link = document.createElement('a');
			link.href = url;
			link.download = 'log-files.txt';
			document.body.appendChild(link);
			link.click();
			document.body.removeChild(link);
			URL.revokeObjectURL(url);
		} catch (error) {
			console.error('Error downloading the log files:', error);
			notifications.error('The log files could not be downloaded.', 3000);
		}
		downloading = false;
	}

	function deleteFiles() {
		modals.open(ConfirmDialog, {
			title: 'Delete log files',
			message: 'All log files on the gateway are deleted. Delete them?',
			labels: {
				cancel: { label: 'Abort', icon: IconCancel },
				confirm: { label: 'Delete', icon: IconTrash }
			},
			onConfirm: async () => {
				modals.close();
				try {
					const response = await fetch('/rest/log/file', { method: 'DELETE', headers: headers() });
					if (!response.ok) throw new Error(String(response.status));
					notifications.success('Log files deleted.', 3000);
				} catch (error) {
					console.error('Error deleting the log files:', error);
					notifications.error('The log files could not be deleted.', 3000);
				}
				getStatus();
			}
		});
	}

	function size(bytes: number): string {
		return bytes < 1024 ? `${bytes} B` : `${Math.round(bytes / 1024)} KB`;
	}

	onMount(() => {
		getSettings();
		getStatus();
		// As an event, not asked for every few seconds: at Debug the HTTP server logs about 80 lines
		// per request, and the page would fill the log it shows
		return socket.on<LogStatus>('log-status', (data) => (status = data));
	});
</script>

<!-- A level, with "Off" for the outputs. Above the level of the firmware there is nothing to send: said next to it. -->
{#snippet levelSelect(
	key: 'level' | 'serial_level' | 'file_level' | 'syslog_level' | 'guest_level',
	highest: number,
	withOff: boolean
)}
	<label
		class="input w-44 shrink-0 pl-0 {f.isDirty(key)
			? 'shadow-[inset_4px_0_0_0_var(--color-red-300)]'
			: ''}"
	>
		<select
			class="h-full flex-1 border-none bg-transparent ps-3 pe-2 outline-none"
			bind:value={f.current[key]}
			data-testid="log-{key}"
		>
			{#if withOff}
				<option value={0}>Off</option>
			{/if}
			{#each LOG_LEVELS.filter((level) => level.value <= highest) as level}
				<option value={level.value}>{level.name}</option>
			{/each}
		</select>
		<DirtyMarker dirty={f.isDirty(key)} onrevert={() => f.revert(key)} />
	</label>
{/snippet}

{#snippet limited(level: number)}
	{#if level > f.current.level}
		<div class="text-warning text-xs" transition:slide|local={{ duration: 200, easing: cubicOut }}>
			Gets lines up to {logLevelName(f.current.level)} - the log level
		</div>
	{/if}
{/snippet}

<!-- The explanations open below their icons: they must not be cut off at the edge of the card -->
<SettingsCard
	collapsible={false}
	overflowX="visible"
	overflowY="visible"
	isDirty={f.anyDirty}
	onRevert={() => f.revertAll()}
>
	{#snippet icon()}
		<IconSettings class="h-6 w-6" />
	{/snippet}
	{#snippet title()}
		<span>Log Settings</span>
	{/snippet}
	{#if !settingsLoaded}
		<Spinner />
	{:else}
		<form
			class="flex w-full flex-col gap-3"
			onsubmit={(event) => {
				event.preventDefault();
				postSettings();
			}}
			novalidate
		>
			<div class="flex flex-wrap items-center justify-between gap-2">
				<div class="flex items-center gap-1 font-bold">
					Log Level
					<InfoPopover label="About the log level">
						<p>
							What the gateway logs at all - the application and the libraries it is built on alike.
							Takes effect when saved, without a restart.
						</p>
						{#if maxLevel >= 4}
							<p class="mt-2">
								<b>Debug</b> and <b>Verbose</b> are for finding faults: they produce hundreds to thousands
								of lines per minute, and the buffer of the gateway holds the last few hundred lines.
							</p>
						{/if}
						{#if maxLevel < 5}
							<p class="mt-2" data-testid="log-built-up-to">
								This firmware was built with the log lines up to <b>{logLevelName(maxLevel)}</b> - there
								is nothing to log above it.
							</p>
						{/if}
					</InfoPopover>
				</div>
				{@render levelSelect('level', maxLevel, false)}
			</div>

			<div class="divider my-0">Outputs</div>

			<div class="flex flex-wrap items-center justify-between gap-2">
				<div>
					<div class="flex items-center gap-1 font-bold">
						Serial Port
						<InfoPopover label="About the serial port">
							<p>
								The USB port of the gateway. Lines are printed as fast as a connected computer reads
								them; without a reader none is printed and nothing waits.
							</p>
						</InfoPopover>
					</div>
					{@render limited(f.current.serial_level)}
				</div>
				{@render levelSelect('serial_level', maxLevel, true)}
			</div>

			<div class="flex flex-wrap items-center justify-between gap-2">
				<div class="min-w-0">
					<div class="flex items-center gap-1 font-bold">
						Files
						<InfoPopover label="About the log files">
							<p>
								Log lines in files on the gateway: they are still there after a restart or a power
								cut. The files take up to {status ? size(status.file.max_bytes) : '512 KB'}; the
								oldest lines make room for new ones.
							</p>
							<p class="mt-2">
								Writing wears the flash memory. At <b>Debug</b> the gateway writes all the time - use
								it to find a fault, not for good.
							</p>
						</InfoPopover>
					</div>
					<!-- Said only when there is something to say: files on the gateway, or an output that is
					     on and has not written yet -->
					{#if status && (status.file.files > 0 || f.baseline.file_level > 0)}
						<div class="text-sm opacity-75" data-testid="log-file-status">
							{#if status.file.files === 0}
								Nothing written yet
							{:else}
								{size(status.file.bytes)} stored in {status.file.files}
								{status.file.files === 1 ? 'file' : 'files'}
							{/if}
							{#if status.file.dropped > 0}
								- {status.file.dropped} lines not written
							{/if}
						</div>
					{/if}
					{@render limited(f.current.file_level)}
				</div>
				<div class="flex flex-wrap items-center justify-end gap-2">
					{#if status && status.file.files > 0}
						<div class="tooltip tooltip-left" data-tip="Download the log files">
							<button
								type="button"
								class="btn btn-primary btn-md"
								aria-label="Download the log files"
								onclick={downloadFiles}
								disabled={downloading}
								data-testid="log-file-download"
							>
								{#if downloading}
									<span class="loading loading-spinner h-6 w-6"></span>
								{:else}
									<IconDownload class="h-6 w-6" />
								{/if}
							</button>
						</div>
						<div class="tooltip tooltip-left" data-tip="Delete the log files">
							<button
								type="button"
								class="btn btn-error btn-md"
								aria-label="Delete the log files"
								onclick={deleteFiles}
								data-testid="log-file-delete"
							>
								<IconTrash class="h-6 w-6" />
							</button>
						</div>
					{/if}
					{@render levelSelect('file_level', maxLevel, true)}
				</div>
			</div>

			<div class="flex flex-wrap items-center justify-between gap-2">
				<div class="min-w-0">
					<div class="flex items-center gap-1 font-bold">
						Syslog Server
						<InfoPopover label="About the syslog server">
							<p>
								Every line as a message to a syslog server in the network (UDP, RFC 5424). A line
								the network does not take at once is not sent again.
							</p>
						</InfoPopover>
					</div>
					{#if status && f.baseline.syslog_level > 0}
						<div class="text-sm opacity-75" data-testid="log-syslog-status">
							{#if status.syslog.address}
								Sending to {status.syslog.address} - {status.syslog.sent} lines sent{#if status.syslog.dropped > 0},
									{status.syslog.dropped} not sent{/if}
							{:else}
								Server not found yet
							{/if}
						</div>
					{/if}
					{@render limited(f.current.syslog_level)}
				</div>
				{@render levelSelect('syslog_level', maxLevel, true)}
			</div>
			{#if f.current.syslog_level > 0 || f.isDirty('syslog_host') || f.isDirty('syslog_port')}
				<!-- Indented on both sides: these belong to the output above, not to the card -->
				<div
					class="flex flex-wrap gap-2 px-4"
					transition:slide|local={{ duration: 300, easing: cubicOut }}
				>
					<div class="min-w-0 flex-1">
						<label class="label" for="syslog-host">Server</label>
						<DirtyField dirty={f.isDirty('syslog_host')} onrevert={() => f.revert('syslog_host')}>
							<input
								type="text"
								id="syslog-host"
								class="input w-full pr-10 {hostError ? 'border-error border-2' : ''}"
								maxlength="253"
								placeholder="Name or IP address"
								bind:value={f.current.syslog_host}
								data-testid="log-syslog-host"
							/>
						</DirtyField>
						<FieldError
							show={hostError}
							message="Please enter the name or the address of the server."
						/>
					</div>
					<div class="w-32">
						<label class="label" for="syslog-port">Port</label>
						<DirtyField dirty={f.isDirty('syslog_port')} onrevert={() => f.revert('syslog_port')}>
							<input
								type="number"
								id="syslog-port"
								class="input w-full pr-10 {portError ? 'border-error border-2' : ''}"
								min="1"
								max="65535"
								bind:value={f.current.syslog_port}
								data-testid="log-syslog-port"
							/>
						</DirtyField>
						<FieldError show={portError} message="1 to 65535" />
					</div>
				</div>
			{/if}

			{#if page.data.features.security}
				<div class="divider my-0">Web Interface</div>

				<div class="flex flex-wrap items-center justify-between gap-2">
					<div>
						<div class="flex items-center gap-1 font-bold">
							Guests Read
							<InfoPopover label="About reading as a guest">
								<p>
									What users without administrator rights see on this page. Administrators see every
									line.
								</p>
								<p class="mt-2">
									At <b>Debug</b> and <b>Verbose</b> the libraries log details of the network and of
									the requests to the gateway. Access tokens are replaced by <code>***</code>.
								</p>
							</InfoPopover>
						</div>
						{@render limited(f.current.guest_level)}
					</div>
					{@render levelSelect('guest_level', maxLevel, true)}
				</div>
			{/if}

			<div class="divider my-0"></div>
			<div class="mb-2 flex flex-wrap justify-end gap-2">
				<button
					class="btn btn-primary"
					type="submit"
					disabled={!f.anyDirty || hostError || portError}
					data-testid="log-settings-save"
				>
					<IconSave class="h-6 w-6" />
					Save
				</button>
			</div>
		</form>
	{/if}
</SettingsCard>
