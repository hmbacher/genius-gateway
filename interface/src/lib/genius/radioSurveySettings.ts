/**
 * What the Radio Survey page shows - the view, the chosen alarm lines, the filters and the height of
 * the drawing - kept in this browser per user, so that the page opens the way that user left it.
 *
 * Not kept here: the arrangement of the map and its lock (they are the gateway's), the selected
 * smoke detector, zoom and position of the map.
 */
import type { SurveyFilter } from './radioSurvey';

export type SurveySettings = {
	mode: 'map' | 'matrix';
	filter: SurveyFilter;
	/** The height of the drawing in px the user gave it; null: the height the page gives it */
	height: number | null;
};

/** The heights of the drawing a user can set */
export const SURVEY_HEIGHT_MIN = 240;
export const SURVEY_HEIGHT_MAX = 2400;

export function clampSurveyHeight(height: number): number {
	return Math.round(Math.min(SURVEY_HEIGHT_MAX, Math.max(SURVEY_HEIGHT_MIN, height)));
}

const STORAGE_KEY = 'gg-radio-survey';

/** What a user who never chose anything sees. Unknown detectors are shown: hidden, nobody notices them. */
export function defaultSurveySettings(): SurveySettings {
	return { mode: 'map', filter: { lines: [], unknown: true, links: true, mark: true }, height: null };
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
		const saved = JSON.parse(text) as {
			mode?: unknown;
			filter?: Record<string, unknown>;
			height?: unknown;
		} | null;
		if (saved?.mode === 'map' || saved?.mode === 'matrix') settings.mode = saved.mode;
		if (typeof saved?.height === 'number' && Number.isFinite(saved.height))
			settings.height = clampSurveyHeight(saved.height);
		const filter = saved?.filter;
		if (filter && typeof filter === 'object') {
			const isId = (id: unknown): id is number => typeof id === 'number' && Number.isInteger(id);
			if (Array.isArray(filter.lines)) settings.filter.lines = [...new Set(filter.lines.filter(isId))];
			// Kept by a version that showed one alarm line or all of them
			else if (isId(filter.line)) settings.filter.lines = [filter.line];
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
			JSON.stringify({
				mode: settings.mode,
				filter: { ...settings.filter, lines: [...settings.filter.lines] },
				height: settings.height
			})
		);
	} catch {
		/* not kept */
	}
}
