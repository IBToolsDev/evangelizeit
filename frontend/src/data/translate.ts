import type { App } from "vue";

let messages: Record<string, string> = {};

/** Use the translations of the boot (boot.ts sets them before the app mounts). */
export function setTranslations(translations: Record<string, string>): void {
	messages = translations || {};
}

/** Translate *text* the way Frappe's __() does: "text:context" first, then "text", then {0} placeholders. */
export function __(text: string, replace?: (string | number)[], context?: string): string {
	let translated = (context && messages[`${text}:${context}`]) || messages[text] || text;
	if (replace) {
		translated = translated.replace(/{(\d+)}/g, (match, index) =>
			replace[index] === undefined ? match : String(replace[index]),
		);
	}
	return translated;
}

/** The Vue plugin that gives every template __(). */
export const translation = {
	install(app: App) {
		app.config.globalProperties.__ = __;
	},
};

declare module "vue" {
	interface ComponentCustomProperties {
		__: typeof __;
	}
}
