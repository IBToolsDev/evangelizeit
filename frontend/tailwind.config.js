import preset, { content } from "frappe-ui/tailwind";

export default {
	presets: [preset],
	content: [...content, "./index.html", "./src/**/*.{vue,ts}"],
	theme: {
		extend: {
			// The one accent: the orange of the EvangelizeIT mark (src/style.css).
			colors: {
				accent: "var(--accent)",
				"accent-ink": "var(--accent-ink)",
				"accent-wash": "var(--accent-wash)",
			},
		},
	},
};
