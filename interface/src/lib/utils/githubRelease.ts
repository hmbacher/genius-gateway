import { compareVersions } from 'compare-versions';

/** What /rest/github-release answers when the gateway could not get the releases from GitHub. */
export type GithubReleaseFailure = {
	error?: string;
	/** "unreachable" | "rate_limited" | "refused" | "bad_answer" */
	error_code?: string;
	/** rate_limited: Unix time from which GitHub answers again, if GitHub told it */
	retry_at?: number;
};

/**
 * A sentence for the user about a release check that failed.
 *
 * "GitHub cannot be reached" and "GitHub's limit of requests is used up" call for different things -
 * check the internet connection of the gateway, or simply wait - so the gateway tells them apart
 * (error_code) and so does the text.
 */
export function githubFailureText(failure: GithubReleaseFailure): string {
	switch (failure.error_code) {
		case 'rate_limited': {
			const when = failure.retry_at
				? 'after ' +
					new Date(failure.retry_at * 1000).toLocaleTimeString([], {
						hour: '2-digit',
						minute: '2-digit'
					})
				: 'later';
			return `GitHub's limit of requests is used up - try again ${when}`;
		}
		case 'unreachable':
			return 'The gateway cannot reach GitHub - check its internet connection';
		default:
			return failure.error || 'The release check at GitHub failed';
	}
}

/** A release as /rest/github-release?all=true lists it */
export type GithubRelease = {
	tag_name: string;
	name: string;
	html_url: string;
	published_at: string;
	prerelease: boolean;
	assets: { name: string; browser_download_url: string }[];
	/** The breaking changes its release notes name, one text (Markdown) per change */
	breaking?: string[];
};

/** The breaking changes of one release an update brings */
export type BreakingRelease = { tag: string; name: string; url: string; changes: string[] };

function newer(a: string, b: string): boolean {
	try {
		return compareVersions(a, b) > 0;
	} catch {
		return false; // not a version number
	}
}

/**
 * The breaking changes an update from `current` to `target` brings, oldest release first.
 *
 * Those of the target and of every release in between: an update skips those releases, and their
 * breaking changes apply all the same. Going back to an older release brings none. Pre-releases
 * count only if one is the target.
 */
export function breakingChangesBetween(
	releases: GithubRelease[],
	current: string,
	target: string
): BreakingRelease[] {
	if (current && !newer(target, current)) return [];
	return releases
		.filter((release) => (release.breaking?.length ?? 0) > 0)
		.filter(
			(release) =>
				release.tag_name === target ||
				(!!current &&
					!release.prerelease &&
					newer(release.tag_name, current) &&
					newer(target, release.tag_name))
		)
		.sort((a, b) => (newer(a.tag_name, b.tag_name) ? 1 : -1))
		.map((release) => ({
			tag: release.tag_name,
			name: release.name || release.tag_name,
			url: release.html_url,
			changes: release.breaking ?? []
		}));
}

function escapeHtml(text: string): string {
	return text
		.replace(/&/g, '&amp;')
		.replace(/</g, '&lt;')
		.replace(/>/g, '&gt;')
		.replace(/"/g, '&quot;')
		.replace(/'/g, '&#39;');
}

function inlineHtml(text: string): string {
	return escapeHtml(text)
		.split(/(`[^`]+`)/)
		.map((part) =>
			part.length > 2 && part.startsWith('`')
				? '<code>' + part.slice(1, -1) + '</code>'
				: part
						.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
						// Emphasis only around whole words, so that a name like sub_device_id stays as it is
						.replace(
							/(^|[\s(])([*_])([^\s*_](?:[^*_]*[^\s*_])?)\2(?=$|[\s).,;:!?])/g,
							'$1<em>$3</em>'
						)
		)
		.join('')
		.replace(
			/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
			'<a class="link" href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
		);
}

/**
 * One breaking change for display: its heading and its text as HTML.
 *
 * Release notes start a breaking change with its short form in bold: that is the heading, and the rest
 * is the text. A change without a short form (`titled` false) is headed by its first line and keeps
 * that line in its text. The text is shown with what release notes use: paragraphs, lists, bold,
 * italics, code and links. Everything else stays text - the notes come from GitHub and are never taken
 * as HTML.
 */
export function breakingChangeHtml(markdown: string): {
	title: string;
	body: string;
	titled: boolean;
} {
	const lines = markdown.split('\n');
	let title: string;
	const short = /^\*\*(.+?)\*\*\s*(.*)$/.exec(lines[0].trim());
	if (short) {
		title = inlineHtml(short[1]);
		lines[0] = short[2];
	} else title = inlineHtml(lines[0].trim().replace(/^[-*]\s+/, ''));

	const html: string[] = [];
	let paragraph: string[] = [];
	let items: string[] = [];
	const flush = () => {
		if (paragraph.length) html.push('<p>' + inlineHtml(paragraph.join(' ')) + '</p>');
		if (items.length)
			html.push(
				'<ul class="list-disc space-y-1 pl-5">' +
					items.map((item) => '<li>' + inlineHtml(item) + '</li>').join('') +
					'</ul>'
			);
		paragraph = [];
		items = [];
	};
	for (const raw of lines) {
		const line = raw.trim();
		const item = /^[-*]\s+(.*)$/.exec(line);
		if (!line) flush();
		else if (item) {
			if (paragraph.length) flush();
			items.push(item[1]);
		} else if (items.length && /^\s/.test(raw)) items[items.length - 1] += ' ' + line;
		else {
			if (items.length) flush();
			paragraph.push(line);
		}
	}
	flush();
	return { title, body: html.join(''), titled: !!short };
}
