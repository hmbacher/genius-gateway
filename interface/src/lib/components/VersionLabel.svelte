<script lang="ts">
	import { APP_VERSION_FULL } from '$lib/version';

	interface Props {
		class?: string;
	}

	let { class: className = '' }: Props = $props();

	// APP_VERSION_FULL is the version with the time of the build ("1.6.2-20261130.192917"); shown is
	// the version itself, the build in the tooltip. The web interface is part of the firmware image -
	// should a browser show an older interface than the firmware it talks to, the banner at the top
	// says so (VersionMismatchBanner).
	const version = APP_VERSION_FULL.split('-')[0];
</script>

<span class={className} title={'Build ' + APP_VERSION_FULL} data-version-label>v{version}</span>
