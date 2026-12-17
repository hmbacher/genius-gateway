/**
 * What the Radio Survey page shows - the view, the alarm line and the filters - kept in this
 * browser per user, so that the page opens the way that user left it.
 *
 * Not kept here: the arrangement of the map and its lock (they are the gateway's), the selected
 * smoke detector, zoom and position of the map.
 */
import type { SurveyFilter } from './radioSurvey';

export type SurveySettings = {
	mode: 'map' | 'matrix';
	filter: SurveyFilter;
};

const STORAGE_KEY = 'gg-radio-survey';

/** What a user who never chose anything sees. Unknown detectors are shown: hidden, nobody notices them. */
export function defaultSurveySettings(): SurveySettings {
	return { mode: 'map', filter: { line: 'all', unknown: true, links: true, mark: true } };
}

/** The key of a user; one for everybody on a gateway without users. */
export function surveySettingsKey(username: string): string {
	return username ? `${STORAGE_KEY}:${username}` : STORAGE_KEY;
}

/** The settings in a stored text. Whatever is missing or not of its kind is the default. */
export function parseSurveySettings(text: string | null): SurveySettings {
	const settings = defaultSurveySettings();
	if (!text) return settings;
	try {
		const saved = JSON.parse(text) as { mode?: unknown; filter?: Record<string, unknown> } | null;
		if (saved?.mode === 'map' || saved?.mode === 'matrix') settings.mode = saved.mode;
		const filter = saved?.filter;
		if (filter && typeof filter === 'object') {
			if (
				filter.line === 'all' ||
				(typeof filter.line === 'number' && Number.isInteger(filter.line))
			)
				settings.filter.line = filter.line;
			if (typeof filter.unknown === 'boolean') settings.filter.unknown = filter.unknown;
			if (typeof filter.links === 'boolean') settings.filter.links = filter.links;
			if (typeof filter.mark === 'boolean') settings.filter.mark = filter.mark;
		}
	} catch {
		/* not readable: the defaults */
	}
	return settings;
}

export function loadSurveySettings(username: string): SurveySettings {
	try {
		return parseSurveySettings(localStorage.getItem(surveySettingsKey(username)));
	} catch {
		return defaultSurveySettings(); // no storage: nothing is kept
	}
}

export function saveSurveySettings(username: string, settings: SurveySettings) {
	try {
		localStorage.setItem(
			surveySettingsKey(username),
			JSON.stringify({ mode: settings.mode, filter: { ...settings.filter } })
		);
	} catch {
		/* not kept */
	}
}
