import vue from "@vitejs/plugin-vue";
import frappeui from "frappe-ui/vite";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vite";

const BASE_URL = "/assets/evangelizeit/frontend/";
const SHELL_HTML = "../evangelizeit/www/evangelize.html";
const SERVICE_WORKER = "../evangelizeit/www/evangelize-sw.js";

export default defineConfig({
	plugins: [
		frappeui({
			frontendRoute: "/evangelize",
			// The shell holds no user data, so the service worker can keep it: the app loads its boot with a GET.
			jinjaBootData: false,
			buildConfig: {
				outDir: "../evangelizeit/public/frontend",
				baseUrl: BASE_URL,
				indexHtmlPath: SHELL_HTML,
			},
		}),
		vue(),
		serviceWorker(),
	],
	resolve: {
		alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
	},
});

/** Writes www/evangelize-sw.js from evangelize-sw.js, with the files of this build to keep for use with no signal. */
function serviceWorker() {
	return {
		name: "evangelizeit-service-worker",
		apply: "build",
		writeBundle: {
			// After frappe-ui's plugin has copied index.html to SHELL_HTML.
			order: "post",
			sequential: true,
			handler(_options, bundle) {
				const files = Object.keys(bundle)
					.filter((file) => file !== "index.html")
					.map((file) => BASE_URL + file)
					.sort();
				const template = readFileSync(new URL("./evangelize-sw.js", import.meta.url), "utf8");
				const version = createHash("sha256").update(template).update(files.join("\n")).digest("hex").slice(0, 12);
				const worker = template
					.replace('const VERSION = "dev";', `const VERSION = ${JSON.stringify(version)};`)
					.replace("const ASSETS = [];", `const ASSETS = ${JSON.stringify(files, null, "\t")};`);
				writeFileSync(SERVICE_WORKER, worker);

				// Frappe renders both files with Jinja (www/evangelize.py, www/evangelize_sw.py).
				for (const path of [SHELL_HTML, SERVICE_WORKER]) {
					if (/\{[{%#]/.test(readFileSync(path, "utf8"))) {
						throw new Error(`${path} holds Jinja syntax, which Frappe would render`);
					}
				}
			},
		},
	};
}
