<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { slide } from 'svelte/transition';
	import { cubicOut } from 'svelte/easing';
	import { user } from '$lib/stores/user';
	import { page } from '$app/state';
	import { notifications } from '$lib/components/toasts/notifications';
	import type { WSLoggerClient, WSLoggerClients, WSLoggerSettings } from '$lib/types/models';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import Collapsible from '$lib/components/Collapsible.svelte';
	import Spinner from '$lib/components/Spinner.svelte';
	import DirtyMarker from '$lib/components/DirtyMarker.svelte';
	import ConnectedClients from './ConnectedClients.svelte';
	import { createDirtyState } from '$lib/utils/dirtyState.svelte';
	import IconLogger from '~icons/tabler/brackets-angle';
	import IconLink from '~icons/tabler/link';
	import IconSettings from '~icons/tabler/adjustments';
	import IconSave from '~icons/tabler/device-floppy';
	import IconKey from '~icons/tabler/key';
	import IconTrash from '~icons/tabler/trash';
	import IconPlus from '~icons/tabler/plus';
	import IconRefresh from '~icons/tabler/refresh';
	import IconCopy from '~icons/tabler/copy';
	import IconEye from '~icons/tabler/eye';
	import IconEyeOff from '~icons/tabler/eye-off';
	import IconCancel from '~icons/tabler/x';
	import { modals } from 'svelte-modals';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import { copyText } from '$lib/utils/clipboard';

	/** How often the status (and the connected clients) is fetched while the page is open. */
	const POLL_MS = 2000;

	const defaultSettings: WSLoggerSettings = {
		wsLoggerEnabled: false
	};

	const f = createDirtyState<WSLoggerSettings>({ ...defaultSettings });
	let settingsLoaded = $state(false);

	/** Saved state and connected clients as the gateway reports them; null until the first answer. */
	let loggerEnabled = $state<boolean | null>(null);
	let clients = $state<WSLoggerClient[]>([]);
	let fetchedAt = $state(0);
	let now = $state(Date.now());

	const wsProtocol = window.location.protocol === 'https:' ? 'wss' : 'ws';

	/** The logger token; '' if there is none, null until the gateway answered. */
	let loggerToken = $state<string | null>(null);
	/** The token is on the screen only while the user asks for it; every visit starts without it. */
	let tokenShown = $state(false);
	/** What stands in place of the hidden token: says nothing about it, not even its length. */
	const HIDDEN_TOKEN = '\u2022'.repeat(12);
	const loggerUrlStart = `${wsProtocol}://${window.location.host}/ws/logger?access_token=`;
	/** What a tool connects to: with the logger token, if there is one. This is what is copied. */
	let loggerUrl = $derived(loggerUrlStart + (loggerToken || '<token>'));
	/** The URL as the page shows it: without the token unless the user asked for it. */
	let shownUrl = $derived(
		loggerUrlStart + (loggerToken ? (tokenShown ? loggerToken : HIDDEN_TOKEN) : '<token>')
	);

	async function tokenRequest(method: 'GET' | 'POST' | 'DELETE') {
		try {
			const response = await fetch('/rest/wslogger/token', { method, headers: headers() });
			if (!response.ok) throw new Error(String(response.status));
			loggerToken = ((await response.json()) as { token: string }).token;
			tokenShown = false; // a new token is not put on the screen unasked either
			if (method === 'POST') notifications.success('New logger token generated.', 3000);
			if (method === 'DELETE') notifications.success('Logger token revoked.', 3000);
		} catch (error) {
			console.error('Error on the logger token:', error);
			if (method !== 'GET') notifications.error('The logger token could not be changed.', 3000);
		}
	}

	/** A new token: asked first when it replaces one, since tools with the old one are disconnected. */
	function generateToken() {
		if (!loggerToken) {
			tokenRequest('POST');
			return;
		}
		modals.open(ConfirmDialog, {
			title: 'Replace logger token',
			message:
				'Tools that connect with the present token are disconnected and must be given the new one. Replace the token?',
			labels: {
				cancel: { label: 'Abort', icon: IconCancel },
				confirm: { label: 'Replace', icon: IconRefresh }
			},
			onConfirm: () => {
				modals.close();
				tokenRequest('POST');
			}
		});
	}

	function revokeToken() {
		modals.open(ConfirmDialog, {
			title: 'Revoke logger token',
			message:
				'Tools that connect with the token are disconnected. Only signed-in users can connect then. Revoke the token?',
			labels: {
				cancel: { label: 'Abort', icon: IconCancel },
				confirm: { label: 'Revoke', icon: IconTrash }
			},
			onConfirm: () => {
				modals.close();
				tokenRequest('DELETE');
			}
		});
	}

	async function copy(text: string, what: string) {
		if (await copyText(text)) notifications.success(`${what} copied.`, 2000);
		else notifications.error('Copying failed - show the token and select it instead.', 4000);
	}

	function headers(): HeadersInit {
		return {
			Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
			'Content-Type': 'application/json'
		};
	}

	async function getStatus() {
		try {
			const response = await fetch('/rest/wslogger/clients', { headers: headers() });
			if (response.ok) {
				const data = (await response.json()) as WSLoggerClients;
				loggerEnabled = data.enabled;
				clients = data.clients ?? [];
				fetchedAt = Date.now();
			}
		} catch (error) {
			console.error('Error fetching WebSocket logger status:', error);
		}
	}

	async function getWSLoggerSettings() {
		try {
			const response = await fetch('/rest/wslogger', { method: 'GET', headers: headers() });
			f.reset(await response.json());
			settingsLoaded = true;
		} catch (error) {
			console.error('Error:', error);
		}
	}

	async function postWSLoggerSettings() {
		try {
			const response = await fetch('/rest/wslogger', {
				method: 'POST',
				headers: headers(),
				body: JSON.stringify(f.current)
			});

			if (response.status == 200) {
				notifications.success('WebSocket Logger settings updated.', 3000);
				f.reset(await response.json());
				getStatus();
			} else {
				notifications.error('Error on updating WebSocket Logger settings.', 3000);
			}
		} catch (error) {
			console.error('Error:', error);
		}
	}

	onMount(() => {
		getWSLoggerSettings();
		getStatus();
		tokenRequest('GET');
		const poll = setInterval(getStatus, POLL_MS);
		const tick = setInterval(() => (now = Date.now()), 1000);
		return () => {
			clearInterval(poll);
			clearInterval(tick);
		};
	});
</script>

{#if $user.admin}
	<div
		class="mx-0 my-1 flex flex-col space-y-4
     sm:mx-8 sm:my-8"
	>
		<!-- The explanation of the logger token opens below its icon: it must not be cut off at the edge of the card -->
		<SettingsCard collapsible={false} overflowX="visible" overflowY="visible">
			{#snippet icon()}
				<IconLogger class="h-6 w-6" />
			{/snippet}
			{#snippet title()}
				<span>WebSocket Logger</span>
			{/snippet}
			{#if loggerEnabled === null}
				<Spinner />
			{:else}
				<div
					class="flex w-full flex-col space-y-1"
					transition:slide|local={{ duration: 300, easing: cubicOut }}
				>
					<div class="rounded-box bg-base-100 flex items-center space-x-3 px-4 py-2">
						<div
							class="mask mask-hexagon h-auto w-10 shrink-0 {loggerEnabled
								? 'bg-success'
								: 'bg-base-300'}"
						>
							<IconLogger
								class="h-auto w-full scale-75 {loggerEnabled
									? 'text-success-content'
									: 'text-base-content/60'}"
							/>
						</div>
						<div>
							<div class="font-bold">Status</div>
							<div class="text-sm opacity-75" data-testid="wslogger-status">
								{loggerEnabled ? 'Active' : 'Disabled - connections are refused'}
							</div>
						</div>
					</div>

					{#if loggerEnabled}
						<div class="rounded-box bg-base-100 flex items-center space-x-3 px-4 py-2">
							<div class="mask mask-hexagon bg-primary h-auto w-10 shrink-0">
								<IconLink class="text-primary-content h-auto w-full scale-75" />
							</div>
							<div class="min-w-0 flex-1">
								<div class="font-bold">URL</div>
								<div class="text-sm break-all opacity-75" data-testid="wslogger-url">
									<code>{shownUrl}</code>
								</div>
							</div>
							{#if loggerToken}
								<div class="tooltip tooltip-left" data-tip="Copy the URL with the token">
									<button
										class="btn btn-ghost btn-sm btn-circle"
										aria-label="Copy URL"
										onclick={() => copy(loggerUrl, 'URL')}
										data-testid="wslogger-url-copy"
									>
										<IconCopy class="h-5 w-5" />
									</button>
								</div>
							{/if}
						</div>

						<div class="rounded-box bg-base-100 flex items-center space-x-3 px-4 py-2">
							<div
								class="mask mask-hexagon h-auto w-10 shrink-0 {loggerToken
									? 'bg-primary'
									: 'bg-base-300'}"
							>
								<IconKey
									class="h-auto w-full scale-75 {loggerToken
										? 'text-primary-content'
										: 'text-base-content/60'}"
								/>
							</div>
							<div class="min-w-0 flex-1">
								<div class="flex items-center gap-1 font-bold">
									Logger Token
									<InfoPopover label="About the logger token">
										<p>
											A logging tool needs this token to receive the packet stream: append it to the
											URL as <code>access_token</code>.
										</p>
										<p class="mt-2">
											There is one token. A new one replaces it - a tool that still uses the old one
											is turned away.
										</p>
									</InfoPopover>
								</div>
								<div class="text-sm break-all opacity-75" data-testid="wslogger-token">
									{#if loggerToken === null}
										...
									{:else if loggerToken}
										<code>{tokenShown ? loggerToken : HIDDEN_TOKEN}</code>
									{:else}
										None - only signed-in users can connect
									{/if}
								</div>
							</div>
							<!-- Icon buttons as in the other rows; only the buttons at the end of a dialog carry text -->
							<div class="flex shrink-0">
								{#if loggerToken}
									<div
										class="tooltip tooltip-left"
										data-tip={tokenShown ? 'Hide the token' : 'Show the token'}
									>
										<button
											class="btn btn-ghost btn-sm btn-circle"
											aria-label={tokenShown ? 'Hide the token' : 'Show the token'}
											aria-pressed={tokenShown}
											onclick={() => (tokenShown = !tokenShown)}
											data-testid="wslogger-token-show"
										>
											{#if tokenShown}
												<IconEyeOff class="h-5 w-5" />
											{:else}
												<IconEye class="h-5 w-5" />
											{/if}
										</button>
									</div>
									<div class="tooltip tooltip-left" data-tip="Copy the token">
										<button
											class="btn btn-ghost btn-sm btn-circle"
											aria-label="Copy the token"
											onclick={() => copy(loggerToken ?? '', 'Token')}
											data-testid="wslogger-token-copy"
										>
											<IconCopy class="h-5 w-5" />
										</button>
									</div>
								{/if}
								<!-- Without a token the button is the one thing to do in this row: in the primary colour -->
								<div
									class="tooltip tooltip-left"
									data-tip={loggerToken ? 'Replace the token' : 'Generate a token'}
								>
									<button
										class="btn btn-sm {loggerToken ? 'btn-ghost btn-circle' : 'btn-primary'}"
										aria-label={loggerToken ? 'Replace the token' : 'Generate a token'}
										onclick={generateToken}
										data-testid="wslogger-token-generate"
									>
										{#if loggerToken}
											<IconRefresh class="h-5 w-5" />
										{:else}
											<IconPlus class="h-5 w-5" />
										{/if}
									</button>
								</div>
								{#if loggerToken}
									<div class="tooltip tooltip-left" data-tip="Revoke the token">
										<button
											class="btn btn-ghost btn-sm btn-circle"
											aria-label="Revoke the token"
											onclick={revokeToken}
											data-testid="wslogger-token-revoke"
										>
											<IconTrash class="text-error h-5 w-5" />
										</button>
									</div>
								{/if}
							</div>
						</div>

						<ConnectedClients {clients} {fetchedAt} {now} />
					{/if}
				</div>
			{/if}

			<Collapsible
				open={true}
				class="shadow-lg"
				isDirty={f.anyDirty}
				onRevert={() => f.revertAll()}
			>
				{#snippet icon()}
					<IconSettings class="h-6 w-6" />
				{/snippet}
				{#snippet title()}
					<span>Settings</span>
				{/snippet}
				{#if !settingsLoaded}
					<Spinner />
				{:else}
					<!-- "fieldset" as in the other forms: it sets the size of the labels -->
					<div class="fieldset py-0">
						<div class="flex items-center w-full">
							<div
								class="self-stretch bg-red-300 transition-all duration-200 ease-out {f.isDirty(
									'wsLoggerEnabled'
								)
									? 'w-1 mr-2'
									: 'w-0'}"
							></div>
							<label class="label cursor-pointer justify-start gap-2 items-center">
								<input
									type="checkbox"
									class="toggle toggle-primary shrink-0"
									bind:checked={f.current.wsLoggerEnabled}
								/>
								<div class="flex items-center gap-2">
									<span>Enable WebSocket Logger</span>
									<DirtyMarker
										dirty={f.isDirty('wsLoggerEnabled')}
										onrevert={() => f.revert('wsLoggerEnabled')}
									/>
								</div>
							</label>
						</div>
					</div>
					{#if !f.current.wsLoggerEnabled && f.isDirty('wsLoggerEnabled')}
						<div
							class="alert alert-info shadow-md mt-1"
							transition:slide|local={{ duration: 300, easing: cubicOut }}
						>
							<span>Clients that are still connected are disconnected when this is saved.</span>
						</div>
					{/if}
					<div class="divider my-2"></div>
					<div class="mb-4 flex flex-wrap justify-end gap-2">
						<div class="tooltip tooltip-left" data-tip="Save WebSocket Logger settings">
							<button
								class="btn btn-primary"
								type="button"
								disabled={!f.anyDirty}
								onclick={() => {
									postWSLoggerSettings();
								}}
							>
								<IconSave class="h-6 w-6" />
								Save
							</button>
						</div>
					</div>
				{/if}
			</Collapsible>
		</SettingsCard>
	</div>
{:else}
	{goto('/')}
{/if}
