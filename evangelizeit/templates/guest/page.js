(() => {
	const page = JSON.parse(document.getElementById("page").textContent);
	const get = (id) => document.getElementById(id);
	const form = get("reply");

	async function call(method, values) {
		const headers = { "Content-Type": "application/json", Accept: "application/json" };
		if (page.csrf_token) headers["X-Frappe-CSRF-Token"] = page.csrf_token;
		const url = `/api/method/evangelizeit.api.guest.${method}?_lang=${encodeURIComponent(page.language)}`;
		const response = await fetch(url, { method: "POST", headers, body: JSON.stringify(values) });
		const body = await response.json().catch(() => ({}));
		if (response.ok) return body.message;
		throw new Error(getMessage(response, body) || page.later);
	}

	// Only a check of the form has a message to show. Every other refusal says "Please try again later".
	function getMessage(response, body) {
		if (response.status !== 417 || body.exc_type !== "ValidationError") return "";
		try {
			const holder = document.createElement("div");
			holder.innerHTML = JSON.parse(JSON.parse(body._server_messages)[0]).message;
			return holder.textContent;
		} catch {
			return "";
		}
	}

	const language = get("language");
	if (language) language.addEventListener("change", () => location.assign(language.value));

	const track = get("track");
	if (track) {
		const marks = get("steps").children;
		const next = get("next");
		const direction = getComputedStyle(track).direction === "rtl" ? -1 : 1;
		const getIndex = () => Math.round(Math.abs(track.scrollLeft) / track.clientWidth);
		const show = () => {
			const index = getIndex();
			for (let i = 0; i < marks.length; i++) marks[i].classList.toggle("on", i <= index);
			if (next) next.hidden = index >= marks.length - 1;
		};
		const move = (steps) =>
			track.scrollTo({ left: direction * (getIndex() + steps) * track.clientWidth, behavior: "smooth" });
		track.addEventListener("scroll", show, { passive: true });
		if (next) next.addEventListener("click", () => move(1));
		track.addEventListener("keydown", (event) => {
			if (event.target.closest("input, textarea")) return;
			const steps = { ArrowRight: direction, ArrowLeft: -direction }[event.key];
			if (!steps) return;
			event.preventDefault();
			move(steps);
		});
	}

	const find = get("find");
	if (find) find.addEventListener("click", findChurches);

	function findChurches() {
		const note = get("find-note");
		const tell = (text) => {
			note.textContent = text;
			note.hidden = !text;
		};
		if (!navigator.geolocation) return tell(page.no_place);
		tell(page.looking);
		navigator.geolocation.getCurrentPosition(
			async ({ coords }) => {
				try {
					const churches = await call("get_nearby_churches", { latitude: coords.latitude, longitude: coords.longitude });
					tell(churches.length ? "" : page.no_church);
					get("churches").replaceChildren(...churches.map(makeChurch));
					get("churches").hidden = !churches.length;
				} catch (error) {
					tell(error.message);
				}
			},
			() => tell(page.no_place),
		);
	}

	function makeChurch(church) {
		const row = document.createElement("li");
		const text = document.createElement("p");
		const name = document.createElement("b");
		name.textContent = church.title;
		const place = [church.city, church.region].filter(Boolean).join(", ");
		text.append(name, document.createElement("br"), [place, church.phone].filter(Boolean).join(". "));
		row.append(text);
		if (/^https?:\/\//.test(church.website || "")) {
			const link = document.createElement("a");
			link.href = church.website;
			link.rel = "noopener noreferrer";
			link.textContent = church.website;
			row.append(link);
		}
		return row;
	}

	if (!form) return;

	// One reference for one reply: a second tap on Send makes no second reply.
	const reference = newUuid();
	// The delete link is only here: no answer of the server holds its token.
	const token = toHex(crypto.getRandomValues(new Uint8Array(16)));
	const withdrawLink = `${location.origin}/g/withdraw/${token}`;
	const isYes = form.dataset.yes === "1";
	const field = (name) => form.elements[name];
	const getWants = () => [...form.querySelectorAll("[name=wants]:checked")].map((input) => input.value);

	form.addEventListener("input", refresh);
	form.addEventListener("submit", send);
	refresh();

	function refresh() {
		const wants = getWants();
		const contact = field("contact").value.trim();
		const isMinor = field("is_minor").checked;
		get("fields").hidden = !isYes && !wants.length;
		get("address-field").hidden = !wants.includes("visit");
		get("minor-hint").hidden = !isMinor;
		get("news").hidden = !contact || isMinor;
		get("will-contact").hidden = !contact;
		showError("");
	}

	function getProblem(values) {
		if (!values.first_name) return page.need_name;
		const needsContact = isYes || values.wants.includes("question") || values.wants.includes("visit");
		if (needsContact && !values.contact) return page.need_contact;
		return "";
	}

	function showError(text) {
		get("error").textContent = text;
		get("error").hidden = !text;
	}

	async function send(event) {
		event.preventDefault();
		const wants = getWants();
		const values = {
			reference,
			token,
			opened: page.opened,
			page: page.name,
			key: page.key,
			language: page.language,
			consent: page.consent,
			wants,
			first_name: field("first_name").value.trim(),
			contact: field("contact").value.trim(),
			address: wants.includes("visit") ? field("address").value.trim() : "",
			message: field("message").value.trim(),
			is_adult: !field("is_minor").checked,
			homepage: field("homepage").value,
		};
		values.church_news = Boolean(values.contact) && values.is_adult && field("church_news").checked;
		const problem = getProblem(values);
		showError(problem);
		if (problem) return;

		const button = form.querySelector("[type=submit]");
		button.disabled = true;
		try {
			const answer = await call("send_reply", values);
			if ("consent" in answer) showNewConsent(answer.consent);
			else showThanks(values);
		} catch (error) {
			showError(error instanceof TypeError ? page.no_signal : error.message);
		} finally {
			button.disabled = false;
		}
	}

	// Nothing was kept, because the church changed this text while the page was open.
	function showNewConsent(text) {
		page.consent = text;
		get("consent").textContent = text;
		showError(page.new_consent);
	}

	function showThanks(values) {
		form.hidden = true;
		get("thanks-title").textContent = page.thanks_to.replace("{0}", values.first_name);
		get("thanks-contact").hidden = !values.contact;
		get("withdraw-link").href = withdrawLink;
		get("withdraw-link").textContent = withdrawLink;
		get("thanks").hidden = false;
		get("thanks").focus();
	}

	get("copy").addEventListener("click", async (event) => {
		try {
			await navigator.clipboard.writeText(withdrawLink);
			event.target.textContent = page.copied;
		} catch {
			// With no clipboard, the link is selected, so the friend can copy it by hand.
			getSelection().selectAllChildren(get("withdraw-link"));
		}
	});

	// The page of the link says whether the church is asked to delete it too, or lets the friend try again.
	get("withdraw").addEventListener("click", async (event) => {
		event.target.disabled = true;
		await call("withdraw_reply", { token }).catch(() => undefined);
		location.assign(withdrawLink);
	});

	function toHex(bytes) {
		return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
	}

	// crypto.randomUUID needs HTTPS, so a site on plain HTTP builds the UUID from random bytes.
	function newUuid() {
		if (crypto.randomUUID) return crypto.randomUUID();
		const bytes = crypto.getRandomValues(new Uint8Array(16));
		bytes[6] = (bytes[6] & 0x0f) | 0x40;
		bytes[8] = (bytes[8] & 0x3f) | 0x80;
		const hex = toHex(bytes);
		return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
	}
})();
