"use strict";

const byId = id => document.getElementById(id);
const storageKey = "watch-next-library";
const emptyLibrary = () => ({watchlist: [], watched: []});
let library = emptyLibrary();
let account = null;
let catalog;
let search = null;
let seed = null;
let picks = [];
let pending;
let noticeTimer;
let saving = false;
let authMode = "login";

function element(tag, text = "", className = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = className;
    return node;
}

function button(label, handler, style = "") {
    const node = element("button", label, style);
    node.type = "button";
    node.onclick = handler;
    return node;
}

function notify(message = "", error = false) {
    clearTimeout(noticeTimer);
    byId("notice").classList.toggle("error", error);
    byId("notice").textContent = message;
    if (message) noticeTimer = setTimeout(() => notify(), error ? 8500 : 3500);
}

async function request(url, method = "GET", body, signal) {
    const response = await fetch(url, {
        method, signal,
        headers: body ? {"Content-Type": "application/json"} : {},
        body: JSON.stringify(body),
    });
    if (response.status === 204) return null;
    const data = await response.json().catch(() => null);
    if (response.status === 401 && account && !url.startsWith("/auth/")) {
        await switchAccount(null);
        throw new Error("Session expired. Sign in to continue with your account.");
    }
    if (!response.ok) {
        const detail = data?.detail;
        if (typeof detail === "string") throw new Error(detail);
        const message = detail?.[0]?.msg?.replace(/^Value error, /, "");
        throw new Error(message || "Request failed. Please try again.");
    }
    return data;
}

// Library rows have both a database ID and a movie ID. Only the latter identifies a film.
function fromEntry(row) {
    return {id: row.movie_id, title: row.movie_title, poster_path: row.poster_path};
}

function cover(movie) {
    const frame = element("div", "", "cover");
    frame.setAttribute("aria-hidden", "true");
    const local = catalog.movies.some(m => m.id === movie.id);
    if (local) frame.style.backgroundImage = "url(/static/prints.svg#film-" + movie.id + ")";
    frame.append(element("span", movie.title));
    if (movie.poster_path && catalog.mode === "live") {
        const image = new Image();
        image.alt = "";
        image.src = "https://image.tmdb.org/t/p/w342" + movie.poster_path;
        image.onerror = () => image.remove();
        frame.append(image);
    }
    return frame;
}

function showCatalog() {
    const sample = catalog.mode === "sample";
    byId("mode").textContent = sample ? "Sample catalog" : "Live catalog · TMDB";
    byId("browse").textContent = sample ? "Browse all " + catalog.movies.length + " films" : "Quick picks";
    for (const movie of catalog.movies) {
        byId("titles").append(button(movie.title, () => recommend(movie)));
    }
    for (const id of [546554, 157336, 120467]) {
        const movie = catalog.movies.find(m => m.id === id);
        const print = button("", () => recommend(movie));
        print.setAttribute("aria-label", "Find films like " + movie.title);
        print.append(cover(movie));
        byId("covers").append(print);
    }
}

function toggleTitles(open) {
    byId("titles").hidden = !open;
    byId("browse").setAttribute("aria-expanded", String(open));
}

// A slow response to an earlier selection must never replace the latest one.
function startResults(title) {
    pending?.abort();
    pending = new AbortController();
    toggleTitles(false);
    document.body.classList.add("exploring");
    byId("results").hidden = false;
    byId("heading").textContent = title;
    byId("heading").focus({preventScroll: true});
    byId("back").hidden = !seed;
    byId("back").textContent = search ? "← Back to search results" : "← Choose another film";
    byId("explain").hidden = !seed;
    byId("cards").replaceChildren(element("p", "Finding films…", "empty"));
    window.scrollTo(0, 0);
    return pending.signal;
}

function inList(name, id) {
    return library[name].some(row => row.movie_id === id);
}

function movieCard(movie) {
    const card = element("article", "", "movie");
    const info = element("div", "", "info");
    const title = element("h3", movie.title);
    if (movie.release_date) title.append(element("small", movie.release_date.slice(0, 4)));
    info.append(title);
    if (seed) {
        info.append(element("strong", movie.score + (movie.score === 1 ? " point" : " points")));
    } else {
        info.append(element("p", movie.overview || "No synopsis available."));
    }
    const top = element("div", "", "top");
    top.append(cover(movie), info);
    card.append(top);
    if (seed) {
        const list = element("ul");
        for (const reason of movie.reasons) {
            const item = element("li");
            item.append(element("b", "+" + reason.points), reason.label);
            list.append(item);
        }
        card.append(list);
    }
    const actions = element("div", "", "actions");
    if (!seed) actions.append(button("Find similar", () => recommend(movie), "primary"));
    if (inList("watched", movie.id)) {
        actions.append(element("small", "✓ Watched"));
    } else {
        if (inList("watchlist", movie.id)) {
            actions.append(element("small", "✓ In watchlist"));
        } else {
            actions.append(button("+ Watchlist", () => change(movie, "watchlist"), seed ? "dark" : ""));
        }
        actions.append(button("Watched", () => change(movie, "watched")));
    }
    card.append(actions);
    return card;
}

function renderCards() {
    const movies = seed ? picks : search?.rows;
    if (!movies) return;
    byId("cards").className = seed ? "picks" : "matches";
    const empty = seed ? "No more matches for this title. Try another film."
        : "No titles found. Try a shorter title or browse the catalog.";
    byId("cards").replaceChildren(...(movies.length ? movies.map(movieCard) : [element("p", empty, "empty")]));
}

function showFailure(error, retry) {
    if (error.name === "AbortError") return;
    const box = element("p", error.message + " ", "empty error");
    box.append(button("Try again", retry, "text"));
    byId("cards").replaceChildren(box);
}

async function find(query) {
    if (!query) return notify("Enter a movie title.", true);
    seed = search = null;
    const signal = startResults("Search results for “" + query + "”");
    try {
        const rows = await request("/movies/search?query=" + encodeURIComponent(query), "GET", undefined, signal);
        if (signal.aborted) return;
        search = {query, rows};
        renderCards();
    } catch (error) {
        showFailure(error, () => find(query));
    }
}

async function recommend(movie) {
    seed = movie;
    picks = null;
    const year = movie.release_date ? " (" + movie.release_date.slice(0, 4) + ")" : "";
    const signal = startResults("If you liked " + movie.title + year);
    const params = new URLSearchParams();
    if (!account) {
        for (const row of library.watched) params.append("watched_movie_ids", row.movie_id);
    }
    const path = "/recommendations/" + movie.id + (params.toString() ? "?" + params : "");
    try {
        const rows = await request(path, "GET", undefined, signal);
        if (signal.aborted) return;
        picks = rows;
        renderCards();
    } catch (error) {
        showFailure(error, () => recommend(movie));
    }
}

function goBack() {
    pending?.abort();
    seed = null;
    if (search) {
        byId("query").value = search.query;
        startResults("Search results for “" + search.query + "”");
        renderCards();
    } else {
        byId("results").hidden = true;
        document.body.classList.remove("exploring");
        byId("query").focus();
    }
}

function readGuest() {
    try {
        const data = JSON.parse(localStorage.getItem(storageKey));
        const valid = rows => Array.isArray(rows) && rows.every(row =>
            Number.isInteger(row?.movie_id) && typeof row.movie_title === "string"
        );
        if (valid(data?.watched) && valid(data?.watchlist)) return data;
    } catch {
        // Browsing still works when a browser blocks local storage.
    }
    return emptyLibrary();
}

function renderLibrary() {
    byId("count").textContent = library.watchlist.length + library.watched.length;
    for (const name of ["watchlist", "watched"]) {
        const watched = name === "watched";
        const shelf = byId(name);
        shelf.replaceChildren();
        byId(name + "-count").textContent = library[name].length;
        if (!library[name].length) {
            shelf.append(element("p", watched ? "Watched films stay out of your picks."
                : "Save a film here to watch later.", "empty"));
        }
        for (const row of library[name]) {
            const movie = fromEntry(row);
            const item = element("article", "", "saved");
            const info = element("div", "", "info");
            info.append(element("h4", movie.title));
            const actions = element("div", "", "actions");
            actions.append(
                button(watched ? "Back to watchlist" : "Mark watched",
                    () => change(movie, watched ? "watchlist" : "watched")),
                button("Remove", () => change(movie, null), "text")
            );
            info.append(actions);
            item.append(cover(movie), info);
            shelf.append(item);
        }
    }
}

async function loadLibrary() {
    if (!account) {
        library = readGuest();
    } else {
        const viewer = account;
        const [watchlist, watched] = await Promise.all([request("/watchlist"), request("/watched")]);
        if (viewer !== account) return;
        library = {watchlist, watched};
    }
    renderLibrary();
}

async function change(movie, target) {
    if (saving) return notify("Finishing your previous change. Try again in a moment.");
    saving = true;
    const wasWatched = inList("watched", movie.id);
    const payload = {movie_id: movie.id, movie_title: movie.title, poster_path: movie.poster_path || null};
    try {
        if (account) {
            if (!target) {
                await request("/" + (wasWatched ? "watched" : "watchlist") + "/" + movie.id, "DELETE");
            } else if (wasWatched) {
                await request("/watched/" + movie.id + "/restore", "POST");
            } else {
                await request("/" + target, "POST", payload);
            }
            await loadLibrary();
        } else {
            const next = emptyLibrary();
            for (const list of ["watchlist", "watched"]) {
                next[list] = library[list].filter(row => row.movie_id !== movie.id);
            }
            if (target) {
                if (next[target].length >= 100) throw new Error("Guest lists hold 100 films each. Sign in to keep more.");
                next[target].unshift(payload);
            }
            localStorage.setItem(storageKey, JSON.stringify(next));
            library = next;
            renderLibrary();
        }
        notify(movie.title + (target ? " added to " + target + "." : " removed."));
        if (seed && (wasWatched || target === "watched")) recommend(seed);
        else renderCards();
    } catch (error) {
        notify(error.message, true);
    } finally {
        saving = false;
    }
}

function setMode(mode) {
    authMode = mode;
    const label = mode === "login" ? "Sign in" : "Create account";
    byId("auth-error").textContent = "";
    byId("account-heading").textContent = label;
    byId("auth").querySelector("button").textContent = label;
    byId("auth").elements.password.autocomplete = mode === "login" ? "current-password" : "new-password";
    byId("switch").textContent = mode === "login" ? "Create an account" : "Sign in instead";
}

async function switchAccount(user) {
    account = user;
    library = emptyLibrary();
    renderLibrary();
    byId("register").hidden = byId("sign-in").hidden = !!account;
    byId("email").hidden = byId("sign-out").hidden = !account;
    byId("email").textContent = account?.email || "";
    byId("storage-note").textContent = account ? "Saved to your account." : "Guest lists stay in this browser.";
    const guest = readGuest();
    if (user && (guest.watchlist.length || guest.watched.length)) {
        try {
            await request("/library/import", "POST", guest);
            localStorage.removeItem(storageKey);
        } catch {
            notify("Guest transfer failed. Your copy is still in this browser. Reload to retry.", true);
        }
    }
    await loadLibrary();
    if (seed) await recommend(seed);
    else renderCards();
}

byId("search").onsubmit = event => {
    event.preventDefault();
    find(byId("query").value.trim());
};
byId("browse").onclick = () => toggleTitles(byId("titles").hidden);
byId("back").onclick = goBack;
byId("explain").onclick = () => byId("score-dialog").showModal();
for (const action of ["sign-in", "register"]) {
    byId(action).onclick = () => {
        byId("auth").reset();
        setMode(action === "sign-in" ? "login" : "register");
        byId("account").showModal();
        byId("auth").elements.email.focus();
    };
}
byId("switch").onclick = () => setMode(authMode === "login" ? "register" : "login");
byId("auth").onsubmit = async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = form.querySelector("button");
    submit.disabled = true;
    try {
        const user = await request("/auth/" + authMode, "POST", Object.fromEntries(new FormData(form)));
        form.reset();
        byId("account").close();
        await switchAccount(user);
    } catch (error) {
        if (byId("account").open) byId("auth-error").textContent = error.message;
        else notify(error.message, true);
    } finally {
        submit.disabled = false;
    }
};
byId("sign-out").onclick = async () => {
    try {
        await request("/auth/logout", "POST");
        await switchAccount(null);
        notify("Signed out.");
    } catch (error) {
        notify(error.message, true);
    }
};

async function init() {
    catalog = await request("/catalog");
    showCatalog();
    await switchAccount(await request("/auth/me"));
}
init().catch(error => notify(error.message, true));
