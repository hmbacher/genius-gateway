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
	import { slideFade } from '$lib/utils/transitions';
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
	import IconSerial from '~icons/tabler/usb';
	import IconFlash from '~icons/tabler/device-sd-card';
	import IconSyslog from '~icons/tabler/server';
	import IconRing from '~icons/tabler/repeat';
	import IconError from '~icons/tabler/circle-x';
	import IconWarning from '~icons/tabler/alert-triangle';
	import IconNotice from '~icons/tabler/alert-square-rounded';
	import { formatDateTime } from '$lib/utils/formatDate';
	import type { Component } from 'svelte';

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

	/** How much of the room for the stored log is used, in percent. */
	const stored = $derived(
		status && status.file.max_bytes > 0
			? Math.min(100, Math.round((status.file.bytes * 100) / status.file.max_bytes))
			: 0
	);
	/** The time of the oldest stored line - none while the gateway did not know the time when it wrote it. */
	const storedSince = $derived.by(() => {
		const at = /^(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d)/.exec(status?.file.since ?? '');
		return at ? formatDateTime(new Date(+at[1], +at[2] - 1, +at[3], +at[4], +at[5])) : '';
	});

	/** "since ..." and, if it happened, how many lines could not be stored. */
	const storedDetail = $derived.by(() => {
		if (!status) return '';
		const parts: string[] = [];
		if (storedSince) parts.push(`since ${storedSince}`);
		if (status.file.dropped > 0)
			parts.push(`${status.file.dropped.toLocaleString('en')} not written`);
		return parts.join(' · ');
	});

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
			link.download = 'log.txt';
			document.body.appendChild(link);
			link.click();
			document.body.removeChild(link);
			URL.revokeObjectURL(url);
		} catch (error) {
			console.error('Error downloading the log files:', error);
			notifications.error('The stored log could not be downloaded.', 3000);
		}
		downloading = false;
	}

	function deleteFiles() {
		modals.open(ConfirmDialog, {
			title: 'Delete stored log',
			message: 'The log stored in the flash memory of the gateway is deleted. Delete it?',
			labels: {
				cancel: { label: 'Abort', icon: IconCancel },
				confirm: { label: 'Delete', icon: IconTrash }
			},
			onConfirm: async () => {
				modals.close();
				try {
					const response = await fetch('/rest/log/file', { method: 'DELETE', headers: headers() });
					if (!response.ok) throw new Error(String(response.status));
					notifications.success('Stored log deleted.', 3000);
				} catch (error) {
					console.error('Error deleting the log files:', error);
					notifications.error('The stored log could not be deleted.', 3000);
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
		<!-- In the colour of the text: the warning colour is hardly readable on a light card -->
		<div
			class="flex items-center gap-1 text-xs"
			transition:slideFade|local={{ duration: 200, easing: cubicOut }}
		>
			<IconNotice class="h-4 w-4 shrink-0" />
			Limited to {logLevelName(f.current.level)} by the Log Level
		</div>
	{/if}
{/snippet}

{#snippet serialInfo()}
	<InfoPopover label="About the serial port">
		<p>
			The USB port of the gateway. Lines are printed as fast as a connected computer reads them;
			without a reader none is printed and nothing waits.
		</p>
	</InfoPopover>
{/snippet}

{#snippet flashInfo()}
	<InfoPopover label="About the log in the flash memory">
		<p>
			Log lines stored in the flash memory of the gateway: they are still there after a restart or a
			power cut. Up to {status ? size(status.file.max_bytes) : '512 KB'} are kept; beyond that the oldest
			lines make room for new ones - nothing has to be deleted.
		</p>
		<p class="mt-2">
			Writing wears the flash memory. At <b>Debug</b> the gateway writes all the time - use it to find
			a fault, not for good.
		</p>
	</InfoPopover>
{/snippet}

{#snippet syslogInfo()}
	<InfoPopover label="About the syslog server">
		<p>
			Every line as a message to a syslog server in the network (UDP, RFC 5424). What is logged
			while the network is away - right after a start, for example - is sent once it is there.
		</p>
	</InfoPopover>
{/snippet}

<!-- The head of an output: its icon (grey while the output is off), its name and its level -->
{#snippet outputHead(
	key: 'serial_level' | 'file_level' | 'syslog_level',
	Icon: Component<{ class?: string }>,
	name: string,
	info: import('svelte').Snippet
)}
	{@const on = f.current[key] > 0}
	<div class="flex flex-wrap items-center gap-3">
		<!-- No room for the icon beside name and level on a phone -->
		<div
			class="mask mask-hexagon hidden h-auto w-10 shrink-0 sm:block {on
				? 'bg-primary'
				: 'bg-base-300'}"
		>
			<Icon class="h-auto w-full scale-75 {on ? 'text-primary-content' : 'text-base-content/60'}" />
		</div>
		<div class="min-w-0 flex-1">
			<div class="flex items-center gap-1 font-bold">
				{name}
				{@render info()}
			</div>
			{@render limited(f.current[key])}
		</div>
		{@render levelSelect(key, maxLevel, true)}
	</div>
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
				<div class="min-w-0 flex-1">
					<div class="flex items-center gap-1 font-bold">
						Log Level
						<InfoPopover label="About the log level">
							<p>
								What the gateway logs at all - the application and the libraries it is built on
								alike. Takes effect when saved, without a restart.
							</p>
							{#if maxLevel >= 4}
								<p class="mt-2">
									<b>Debug</b> and <b>Verbose</b> are for finding faults: they produce hundreds to thousands
									of lines per minute, and the buffer of the gateway holds the last few hundred lines.
								</p>
							{/if}
							{#if maxLevel < 5}
								<p class="mt-2" data-testid="log-built-up-to">
									This firmware was built with the log lines up to <b>{logLevelName(maxLevel)}</b> -
									there is nothing to log above it.
								</p>
							{/if}
						</InfoPopover>
					</div>
				</div>
				{@render levelSelect('level', maxLevel, false)}
				{#if f.current.level >= 5}
					<div class="w-full" transition:slideFade|local={{ duration: 200, easing: cubicOut }}>
						<div class="alert alert-warning items-start gap-2 p-2" data-testid="log-verbose-hint">
							<IconWarning class="mt-0.5 h-5 w-5 shrink-0" />
							<span class="text-sm">
								Only the gateway application logs at Verbose - the libraries log up to Debug.
							</span>
						</div>
					</div>
				{/if}
			</div>

			<div class="divider my-0">Outputs</div>

			<!-- An output is a block: its level in the head, what belongs to it alone below -->
			<div class="rounded-box bg-base-100 px-4 py-2">
				{@render outputHead('serial_level', IconSerial, 'Serial Port', serialInfo)}
			</div>

			<div class="rounded-box bg-base-100 px-4 py-2">
				{@render outputHead('file_level', IconFlash, 'Flash Memory', flashInfo)}
				<!-- Only when there is a stored log. No sizes: how many lines and since when is what a
				     user can do something with; the gauge tells how much room is left -->
				{#if status && status.file.bytes > 0}
					<div
						class="border-base-200 mt-2 flex items-center gap-3 border-t pt-2"
						data-testid="log-file-status"
					>
						<!-- Never a warning colour and no "100%": a log that reached its size is not full,
						     it goes on and lets its oldest lines go -->
						<div
							class="tooltip tooltip-right shrink-0 before:max-w-[min(20rem,calc(100vw-6rem))]"
							data-tip={status.file.rotating
								? 'The log has reached its size: the oldest lines make room for new ones. Nothing has to be deleted'
								: `${stored}% of the room for the log is used. Beyond it the oldest lines make room for new ones`}
						>
							<div
								class="radial-progress text-primary text-xs font-semibold shadow-[inset_0_0_0_4px_var(--color-base-300)]"
								style="--value:{status.file.rotating
									? 100
									: stored}; --size:2.75rem; --thickness:4px;"
								role="progressbar"
								aria-valuenow={status.file.rotating ? 100 : stored}
								aria-valuemin="0"
								aria-valuemax="100"
								data-testid="log-file-gauge"
							>
								{#if status.file.rotating}
									<IconRing class="h-5 w-5" />
								{:else}
									<span class="text-base-content">{stored}%</span>
								{/if}
							</div>
						</div>
						<div class="min-w-0 flex-1">
							<!-- First what the stored log holds that is worth a look - grey while there is none; with a
							     count the icon is filled red or yellow, its outline dark in every theme so that the sign
							     inside stays readable. Below it since when the log reaches back -->
							<div class="flex flex-wrap items-center gap-x-4" data-testid="log-file-counts">
								{#if status.file.errors === undefined || status.file.warnings === undefined}
									<span class="opacity-50">...</span>
								{:else}
									{@const errors = status.file.errors}
									{@const warnings = status.file.warnings}
									<span
										class="inline-flex items-center gap-1 {errors > 0 ? '' : 'opacity-50'}"
										data-testid="log-file-errors"
									>
										<IconError
											class="h-5 w-5 shrink-0 {errors > 0
												? 'text-neutral-900 [&>path]:fill-error'
												: ''}"
										/>
										{errors.toLocaleString('en')}
										{errors === 1 ? 'error' : 'errors'}
									</span>
									<span
										class="inline-flex items-center gap-1 {warnings > 0 ? '' : 'opacity-50'}"
										data-testid="log-file-warnings"
									>
										<IconWarning
											class="h-5 w-5 shrink-0 {warnings > 0
												? 'text-neutral-900 [&>path]:fill-warning'
												: ''}"
										/>
										{warnings.toLocaleString('en')}
										{warnings === 1 ? 'warning' : 'warnings'}
									</span>
								{/if}
							</div>
							{#if storedDetail}
								<div class="text-sm opacity-60" data-testid="log-file-detail">{storedDetail}</div>
							{/if}
						</div>
						<span class="inline-flex flex-row">
							<div class="tooltip tooltip-left" data-tip="Download the stored log">
								<button
									type="button"
									class="btn btn-ghost btn-circle btn-sm"
									aria-label="Download the stored log"
									onclick={downloadFiles}
									disabled={downloading}
									data-testid="log-file-download"
								>
									{#if downloading}
										<span class="loading loading-spinner h-5 w-5"></span>
									{:else}
										<IconDownload class="h-6 w-6" />
									{/if}
								</button>
							</div>
							<div class="tooltip tooltip-left" data-tip="Delete the stored log">
								<button
									type="button"
									class="btn btn-ghost btn-circle btn-sm"
									aria-label="Delete the stored log"
									onclick={deleteFiles}
									data-testid="log-file-delete"
								>
									<IconTrash class="text-error h-6 w-6" />
								</button>
							</div>
						</span>
					</div>
				{/if}
			</div>

			<div class="rounded-box bg-base-100 px-4 py-2">
				{@render outputHead('syslog_level', IconSyslog, 'Syslog Server', syslogInfo)}
				{#if f.current.syslog_level > 0 || f.isDirty('syslog_host') || f.isDirty('syslog_port')}
					<div
						class="border-base-200 mt-2 border-t pt-1 pb-1"
						transition:slide|local={{ duration: 300, easing: cubicOut }}
					>
						<!-- "fieldset" as in the other forms: it sets the size of the field labels -->
						<div class="fieldset">
							<div class="flex flex-wrap gap-2">
								<div class="min-w-0 flex-1">
									<label class="label" for="syslog-host">Server</label>
									<DirtyField
										dirty={f.isDirty('syslog_host')}
										onrevert={() => f.revert('syslog_host')}
									>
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
									<DirtyField
										dirty={f.isDirty('syslog_port')}
										onrevert={() => f.revert('syslog_port')}
									>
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
						</div>
						{#if status && f.baseline.syslog_level > 0}
							<div class="mt-1 text-sm opacity-75" data-testid="log-syslog-status">
								{#if status.syslog.address}
									Sending to {status.syslog.address} · {status.syslog.sent.toLocaleString('en')}
									{status.syslog.sent === 1 ? 'line' : 'lines'} sent{#if status.syslog.dropped > 0}
										· {status.syslog.dropped.toLocaleString('en')} not sent{/if}
								{:else}
									Server not found yet
								{/if}
							</div>
						{/if}
					</div>
				{/if}
			</div>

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
