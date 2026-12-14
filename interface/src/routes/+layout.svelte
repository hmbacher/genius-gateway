<script lang="ts">
	import type { LayoutData } from './$types';
	import { onDestroy, onMount } from 'svelte';
	import { user } from '$lib/stores/user';
	import { telemetry } from '$lib/stores/telemetry';
	import { analytics } from '$lib/stores/analytics';
	import { batteryHistory } from '$lib/stores/battery';
	import { socket } from '$lib/stores/socket';
	import type { userProfile } from '$lib/stores/user';
	import { page } from '$app/state';
	import { Modals } from 'svelte-modals';
	import Toast from '$lib/components/toasts/Toast.svelte';
	import VersionMismatchBanner from '$lib/components/VersionMismatchBanner.svelte';
	import { notifications } from '$lib/components/toasts/notifications';
	import { fade } from 'svelte/transition';
	import '../app.css';
	import Menu from './menu.svelte';
	import Statusbar from './statusbar.svelte';
	import VersionLabel from '$lib/components/VersionLabel.svelte';
	import Login from './login.svelte';
	import type { Analytics } from '$lib/types/models';
	import type { RSSI } from '$lib/types/models';
	import type { Battery } from '$lib/types/models';
	import type { OTAStatus } from '$lib/types/models';
	import { geniusDevices } from '$lib/stores/geniusDevices.svelte';
	import { cc1101Status } from '$lib/stores/cc1101.svelte';
	import { checkUnreadableDevices } from '$lib/genius/unreadableDevices';
	import { checkHaConflicts } from '$lib/genius/haConflicts';
	import { jsonDateReviver } from '$lib/utils/misc';
	import { activeStatusFlags, statusFlagLabels, STATUS_FAULT_MASK } from '$lib/genius/status';
	import type {
		GeniusDevices,
		AlarmState,
		DeviceStatusEvent,
		DeviceRuntimeEvent,
		CC1101Status
	} from '$lib/types/models';
	import { deviceRuntime } from '$lib/stores/deviceRuntime.svelte';

	interface Props {
		data: LayoutData;
		children?: import('svelte').Snippet;
	}

	let { data, children }: Props = $props();

	onMount(async () => {
		if ($user.bearer_token !== '') {
			await validateUser($user);
		}
		if (!(page.data.features.security && $user.bearer_token === '')) {
			initSocket();

			// Fetch Genius devices on page load
			await getGeniusDevices();
			// Genius Gateway: last seen / signal of the supervised radio modules (RAM-only values)
			await getDeviceRuntime();
			// Fetch initial CC1101 radio status
			await getCC1101Status();
			await tellAboutLostDevices();
		}
	});

	const initSocket = () => {
		const ws_token = page.data.features.security ? '?access_token=' + $user.bearer_token : '';
		const ws_protocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
		socket.init(
			`${ws_protocol}://${window.location.host}/ws/events${ws_token}`,
			page.data.features.event_use_json
		);
		addEventListeners();
	};

	onDestroy(() => {
		removeEventListeners();
	});

	const addEventListeners = () => {
		socket.on('open', handleOpen);
		socket.on('close', handleClose);
		socket.on('error', handleError);
		socket.on('rssi', handleNetworkStatus);
		socket.on('notification', handleNotification);
		if (page.data.features.analytics) socket.on('analytics', handleAnalytics);
		if (page.data.features.battery) socket.on('battery', handleBattery);
		if (page.data.features.download_firmware) socket.on('otastatus', handleOTA);
		// Genius Gateway: Listen for alarm state changes
		socket.on<AlarmState>('alarm', handleAlarm);
		// Genius Gateway: Listen for smoke detector status changes (battery low, faults)
		socket.on<DeviceStatusEvent>('device-status', handleDeviceStatus);
		// Genius Gateway: Listen for last seen / signal changes of supervised radio modules
		socket.on<DeviceRuntimeEvent>('device-runtime', deviceRuntime.apply);
		// Genius Gateway: Listen for CC1101 radio lifecycle state
		socket.on<CC1101Status>('cc1101_status', handleCC1101Status);
	};

	const removeEventListeners = () => {
		socket.off('analytics', handleAnalytics);
		socket.off('open', handleOpen);
		socket.off('close', handleClose);
		socket.off('rssi', handleNetworkStatus);
		socket.off('notification', handleNotification);
		socket.off('battery', handleBattery);
		socket.off('otastatus', handleOTA);
		// Genius Gateway: Stop listening for alarm state changes
		socket.off('alarm', handleAlarm);
		socket.off('device-status', handleDeviceStatus);
		socket.off('device-runtime', deviceRuntime.apply);
		socket.off('cc1101_status', handleCC1101Status);
	};

	async function validateUser(userdata: userProfile) {
		try {
			const response = await fetch('/rest/verifyAuthorization', {
				method: 'GET',
				headers: {
					Authorization: 'Bearer ' + userdata.bearer_token,
					'Content-Type': 'application/json'
				}
			});
			if (response.status !== 200) {
				user.invalidate();
			}
		} catch (error) {
			console.error('Error:', error);
		}
	}

	const handleOpen = () => {
		notifications.success('Connection to device established', 5000);
	};

	const handleClose = () => {
		notifications.error('Connection to device lost', 5000);
		telemetry.setRSSI({ rssi: 0, ssid: '' });
	};

	const handleError = (data: any) => console.error(data);

	const handleNotification = (data: any) => {
		switch (data.type) {
			case 'info':
				notifications.info(data.message, 5000);
				break;
			case 'warning':
				notifications.warning(data.message, 5000);
				break;
			case 'error':
				notifications.error(data.message, 5000);
				break;
			case 'success':
				notifications.success(data.message, 5000);
				break;
			default:
				break;
		}
	};

	const handleAnalytics = (data: Analytics) => analytics.addData(data);

	const handleNetworkStatus = (data: RSSI) => telemetry.setRSSI(data);

	const handleBattery = (data: Battery) => {
		telemetry.setBattery(data);
		batteryHistory.addData(data);
	};

	const handleOTA = (data: OTAStatus) => {
		telemetry.setOTAStatus(data);
	};

	/* Fetches the Genius devices from the backend and updates the geniusDevices store.
	 * This function is called on page load to populate the devices.
	 */
	async function getDeviceRuntime() {
		try {
			const response = await fetch('/rest/gateway-devices/runtime', {
				method: 'GET',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
			if (response.status === 200) {
				// The values live in the gateway's RAM: what it returns is all there is
				deviceRuntime.clear();
				deviceRuntime.apply((await response.json()) as DeviceRuntimeEvent);
			}
		} catch (error) {
			console.error('Error:', error);
		}
	}

	async function getGeniusDevices() {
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
			} else {
				console.error('Failed to fetch Genius smoke detectors. Status:', response.status);
			}
		} catch (error) {
			console.error('Error:', error);
		}
		return;
	}

	const handleCC1101Status = (status: CC1101Status) => cc1101Status.set(status);

	/* Fetches the initial CC1101 radio lifecycle state (subsequent updates arrive via the
	 * cc1101_status socket event). */
	async function getCC1101Status() {
		try {
			const response = await fetch('/rest/cc1101/status', {
				method: 'GET',
				headers: {
					Authorization: data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
			if (response.status === 200) {
				cc1101Status.set(await response.json());
			}
		} catch (error) {
			console.error('Error fetching CC1101 status:', error);
		}
	}

	const handleAlarm = async (data: AlarmState) => {
		if (geniusDevices.isAlarming === false && data.isAlarming === true) {
			notifications.error('Smoke detected!', 5000);
		}
		// Reload Genius devices to obtain alarming ones
		await getGeniusDevices();
	};

	const handleDeviceStatus = async () => {
		// The event only says that something changed. Remember which faults every detector
		// reported so far, reload the list and name what is new - per detector and fault.
		const before = new Map(
			geniusDevices.devices.map((d) => [d.id, activeStatusFlags(d) & STATUS_FAULT_MASK])
		);
		await getGeniusDevices();
		for (const device of geniusDevices.devices) {
			const known = before.get(device.id);
			if (known === undefined) continue; // detector new to this browser: nothing to compare with
			const added = activeStatusFlags(device) & STATUS_FAULT_MASK & ~known;
			if (!added) continue;
			const name = device.location || `Smoke detector ${device.smokeDetector.sn}`;
			notifications.warning(`${name}: ${statusFlagLabels(added).join(', ')}`, 8000);
		}
	};

	/* Handles successful sign-in by initializing the socket connection
	 * and loading the Genius devices from the backend.
	 */
	/* Smoke detectors whose file the gateway could not read at its start: administrators are told */
	async function tellAboutLostDevices() {
		if (!$user.admin) return;
		const authorization = data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic';
		await checkUnreadableDevices(authorization);
		// ... and smoke detectors or alarm lines that another gateway publishes to Home Assistant as well
		await checkHaConflicts(authorization);
	}

	const handleSignIn = async () => {
		initSocket();
		await getGeniusDevices();
		await getCC1101Status();
		await tellAboutLostDevices();
	};

	let menuOpen = $state(false);
</script>

<svelte:head>
	<title>{page.data.title}</title>
</svelte:head>


{#if page.data.features.security && $user.bearer_token === ''}
	<Login signIn={handleSignIn} />
{:else}
	<VersionMismatchBanner />
	<div class="drawer lg:drawer-open">
		<input id="main-menu" type="checkbox" class="drawer-toggle" bind:checked={menuOpen} />
		<!-- Where the navigation is hidden the content fills the screen, so that the version (below)
		     sits at the very bottom of a short page too -->
		<div class="drawer-content flex min-h-dvh flex-col lg:min-h-0">
			<!-- Status bar content here -->
			<Statusbar />

			<!-- Main page content here -->
				{@render children?.()}

			<!-- With the navigation hidden its footer - and the version in it - is out of sight: the
			     version is shown at the bottom of every page instead -->
			<div class="mt-auto pt-2 pb-3 text-center text-xs opacity-60 lg:hidden" data-version-footer>
				{page.data.appName}
				<VersionLabel />
			</div>
		</div>
		<!-- Side Navigation -->
		<div class="drawer-side z-30 shadow-lg">
			<label for="main-menu" class="drawer-overlay"></label>
			<Menu
				closeMenu={() => {
					menuOpen = false;
				}}
			/>
		</div>
	</div>
{/if}

<Modals>
	<!-- svelte-ignore a11y_click_events_have_key_events -->
	{#snippet backdrop({ close })}
		<div
			class="fixed inset-0 z-40 max-h-full max-w-full bg-black/20 backdrop-blur-sm"
			transition:fade|global
			onclick={() => close()}
			role="button"
			tabindex="0"
			aria-label="Close modal"
		></div>
	{/snippet}
</Modals>

<Toast />
