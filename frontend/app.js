const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("movie-search");
const searchSection = document.getElementById("search-section");
const searchResults = document.getElementById("search-results");
const recommendationResults = document.getElementById("recommendations");
const watchlistContainer = document.getElementById("watchlist");
const watchedContainer = document.getElementById("watched");
const statusMessage = document.getElementById("status-message");
const authDialog = document.getElementById("auth-dialog");
const authForm = document.getElementById("auth-form");
const authError = document.getElementById("auth-error");

let currentUser = null;
let authMode = "login";
let guestLibrary = readGuestLibrary();

async function request(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        headers: {
            ...(options.headers || {}),
            ...(options.body ? { "Content-Type": "application/json" } : {}),
        },
    });

    if (response.status === 204) {
        return null;
    }

    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.detail || "Something went wrong. Please try again.");
    }
    return data;
}

function readGuestLibrary() {
    try {
        const saved = JSON.parse(localStorage.getItem("watch-next-library") || "{}");
        if (!saved || typeof saved !== "object") {
            return { watchlist: [], watched: [] };
        }
        return {
            watchlist: Array.isArray(saved.watchlist) ? saved.watchlist : [],
            watched: Array.isArray(saved.watched) ? saved.watched : [],
        };
    } catch (error) {
        if (!(error instanceof SyntaxError)) {
            throw error;
        }
        return { watchlist: [], watched: [] };
    }
}

function saveGuestLibrary() {
    localStorage.setItem("watch-next-library", JSON.stringify(guestLibrary));
}

function setStatus(message, isError = false) {
    statusMessage.textContent = message;
    statusMessage.classList.toggle("is-error", isError);
}

function makeButton(label, className, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.textContent = label;
    button.addEventListener("click", onClick);
    return button;
}

function makeMoviePayload(movie) {
    return {
        movie_id: movie.id ?? movie.movie_id,
        movie_title: movie.title ?? movie.movie_title,
        poster_path: movie.poster_path || null,
    };
}

function makePoster(posterPath, title) {
    const poster = document.createElement("div");
    poster.className = "movie-poster";
    if (posterPath) {
        const image = document.createElement("img");
        image.src = `https://image.tmdb.org/t/p/w342${posterPath}`;
        image.alt = `${title} poster`;
        image.loading = "lazy";
        image.addEventListener("error", () => {
            poster.replaceChildren();
            poster.classList.add("poster-placeholder");
            poster.textContent = title.slice(0, 1).toUpperCase();
        }, { once: true });
        poster.appendChild(image);
    } else {
        poster.classList.add("poster-placeholder");
        poster.textContent = title.slice(0, 1).toUpperCase();
    }
    return poster;
}

function renderSearchResults(movies) {
    searchResults.replaceChildren();

    if (movies.length === 0) {
        const emptyMessage = document.createElement("p");
        emptyMessage.className = "empty-message";
        emptyMessage.textContent = "No movies found. Try another title.";
        searchResults.appendChild(emptyMessage);
        return;
    }

    for (const movie of movies) {
        const card = document.createElement("article");
        card.className = "movie-card search-card";
        card.appendChild(makePoster(movie.poster_path, movie.title));

        const details = document.createElement("div");
        details.className = "movie-card-details";
        const title = document.createElement("h3");
        const year = movie.release_date ? ` (${movie.release_date.slice(0, 4)})` : "";
        title.textContent = `${movie.title}${year}`;

        const overview = document.createElement("p");
        overview.className = "movie-overview";
        overview.textContent = movie.overview || "Explore this title to discover movies with a similar feel.";

        const actions = document.createElement("div");
        actions.className = "card-actions";
        actions.append(
            makeButton("Find my next watch", "button button-accent", (event) => {
                showRecommendations(movie, event.currentTarget);
            }),
            makeButton("Add to watchlist", "button button-quiet", (event) => {
                addToWatchlist(movie, event.currentTarget);
            }),
        );

        details.append(title, overview, actions);
        card.appendChild(details);
        searchResults.appendChild(card);
    }
}

async function searchMovies(event) {
    event.preventDefault();
    const query = searchInput.value.trim();
    searchResults.replaceChildren();
    recommendationResults.replaceChildren();
    recommendationResults.hidden = true;
    searchSection.hidden = false;

    if (!query) {
        setStatus("Enter a movie title to search.", true);
        searchInput.focus();
        return;
    }

    const button = document.getElementById("search-button");
    button.disabled = true;
    setStatus("Searching the TMDB movie library…");

    try {
        const movies = await request(`/movies/search?query=${encodeURIComponent(query)}`);
        renderSearchResults(movies);
        setStatus("");
    } catch (error) {
        setStatus(error.message, true);
    } finally {
        button.disabled = false;
    }
}

async function showRecommendations(movie, button) {
    if (button) {
        button.disabled = true;
    }
    recommendationResults.replaceChildren();
    recommendationResults.hidden = false;
    recommendationResults.scrollIntoView({ behavior: "smooth", block: "start" });
    setStatus(`Finding picks inspired by ${movie.title}…`);

    try {
        const watchedIds = currentUser
            ? []
            : guestLibrary.watched.map((item) => item.movie_id);
        const query = watchedIds
            .map((id) => `watched_movie_ids=${encodeURIComponent(id)}`)
            .join("&");
        const suffix = query ? `?${query}` : "";
        const recommendations = await request(`/recommendations/${movie.id}${suffix}`);
        const heading = document.createElement("div");
        heading.className = "section-heading recommendation-heading";
        const intro = document.createElement("div");
        const eyebrow = document.createElement("p");
        eyebrow.className = "eyebrow";
        eyebrow.textContent = "CURATED FOR YOU";
        const title = document.createElement("h2");
        title.textContent = `If you liked ${movie.title}`;
        intro.append(eyebrow, title);
        const note = document.createElement("span");
        note.className = "section-note";
        note.textContent = recommendations[0]?.source === "metadata"
            ? "Matches based on TMDB movie details"
            : "AI picks from TMDB titles";
        heading.append(intro, note);
        recommendationResults.appendChild(heading);

        if (recommendations.length === 0) {
            const emptyMessage = document.createElement("p");
            emptyMessage.className = "empty-message";
            emptyMessage.textContent = "No similar movies were found this time. Try another starting point.";
            recommendationResults.appendChild(emptyMessage);
        }

        const grid = document.createElement("div");
        grid.className = "movie-grid recommendation-grid";
        for (const recommendation of recommendations) {
            const card = document.createElement("article");
            card.className = "movie-card recommendation-card";
            card.appendChild(makePoster(recommendation.poster_path, recommendation.title));

            const details = document.createElement("div");
            details.className = "movie-card-details";
            const title = document.createElement("h3");
            const year = recommendation.release_date
                ? ` (${recommendation.release_date.slice(0, 4)})`
                : "";
            title.textContent = `${recommendation.title}${year}`;

            const score = document.createElement("p");
            score.className = "match-score";
            score.textContent = recommendation.source === "metadata"
                ? `Similarity · ${recommendation.score} points`
                : `AI match · ${recommendation.score}/100`;

            const reasons = document.createElement("ul");
            reasons.className = "reason-list";
            for (const reason of recommendation.reasons) {
                const item = document.createElement("li");
                item.textContent = reason;
                reasons.appendChild(item);
            }

            const actions = document.createElement("div");
            actions.className = "card-actions";
            actions.appendChild(
                makeButton("Add to watchlist", "button button-quiet", (event) => {
                    addToWatchlist(recommendation, event.currentTarget);
                }),
            );
            details.append(title, score, reasons, actions);
            card.append(details);
            grid.appendChild(card);
        }
        recommendationResults.appendChild(grid);
        setStatus("");
    } catch (error) {
        setStatus(error.message, true);
    } finally {
        if (button) {
            button.disabled = false;
        }
    }
}

function findMovie(collection, movieId) {
    return guestLibrary[collection].find((movie) => movie.movie_id === movieId);
}

async function addToWatchlist(movie, button) {
    button.disabled = true;
    const payload = makeMoviePayload(movie);
    try {
        if (currentUser) {
            await request("/watchlist", {
                method: "POST",
                body: JSON.stringify(payload),
            });
        } else {
            if (findMovie("watched", payload.movie_id)) {
                throw new Error("This movie is already marked watched.");
            }
            if (findMovie("watchlist", payload.movie_id)) {
                throw new Error("This movie is already in your watchlist.");
            }
            guestLibrary.watchlist.unshift({
                ...payload,
                added_at: new Date().toISOString(),
            });
            saveGuestLibrary();
        }
        await loadLibrary();
        setStatus(`${payload.movie_title} added to your watchlist.`);
    } catch (error) {
        setStatus(error.message, true);
    } finally {
        button.disabled = false;
    }
}

function makeLibraryCard(movie, type) {
    const card = document.createElement("article");
    card.className = "library-card";
    card.appendChild(makePoster(movie.poster_path, movie.movie_title));

    const details = document.createElement("div");
    details.className = "library-card-details";
    const title = document.createElement("h4");
    title.textContent = movie.movie_title;
    details.appendChild(title);

    const actions = document.createElement("div");
    actions.className = "card-actions";
    if (type === "watchlist") {
        actions.append(
            makeButton("Watched", "button button-small button-accent", (event) => {
                moveToWatched(movie, event.currentTarget);
            }),
            makeButton("Remove", "button button-small button-quiet", (event) => {
                removeMovie("watchlist", movie, event.currentTarget);
            }),
        );
    } else {
        actions.appendChild(
            makeButton("Unmark", "button button-small button-quiet", (event) => {
                removeMovie("watched", movie, event.currentTarget);
            }),
        );
    }
    details.appendChild(actions);
    card.appendChild(details);
    return card;
}

function renderLibraryList(container, movies, type) {
    container.replaceChildren();
    const count = document.getElementById(`${type}-count`);
    count.textContent = String(movies.length);

    if (movies.length === 0) {
        const emptyMessage = document.createElement("p");
        emptyMessage.className = "empty-message library-empty";
        emptyMessage.textContent = type === "watchlist"
            ? "Save a film here for later."
            : "Films you’ve watched will live here.";
        container.appendChild(emptyMessage);
        return;
    }
    for (const movie of movies) {
        container.appendChild(makeLibraryCard(movie, type));
    }
}

async function loadLibrary() {
    if (currentUser) {
        const [watchlist, watched] = await Promise.all([
            request("/watchlist"),
            request("/watched"),
        ]);
        renderLibraryList(watchlistContainer, watchlist, "watchlist");
        renderLibraryList(watchedContainer, watched, "watched");
    } else {
        renderLibraryList(watchlistContainer, guestLibrary.watchlist, "watchlist");
        renderLibraryList(watchedContainer, guestLibrary.watched, "watched");
    }
}

async function moveToWatched(movie, button) {
    button.disabled = true;
    try {
        const payload = makeMoviePayload(movie);
        if (currentUser) {
            await request("/watched", {
                method: "POST",
                body: JSON.stringify(payload),
            });
        } else {
            guestLibrary.watchlist = guestLibrary.watchlist.filter(
                (item) => item.movie_id !== payload.movie_id,
            );
            if (!findMovie("watched", payload.movie_id)) {
                guestLibrary.watched.unshift({
                    ...payload,
                    watched_at: new Date().toISOString(),
                });
            }
            saveGuestLibrary();
        }
        await loadLibrary();
        setStatus(`${payload.movie_title} marked as watched.`);
    } catch (error) {
        setStatus(error.message, true);
    } finally {
        button.disabled = false;
    }
}

async function removeMovie(collection, movie, button) {
    button.disabled = true;
    try {
        if (currentUser) {
            await request(`/${collection}/${movie.movie_id}`, { method: "DELETE" });
        } else {
            const localCollection = collection === "watchlist" ? "watchlist" : "watched";
            guestLibrary[localCollection] = guestLibrary[localCollection].filter(
                (item) => item.movie_id !== movie.movie_id,
            );
            saveGuestLibrary();
        }
        await loadLibrary();
        setStatus(collection === "watchlist"
            ? `${movie.movie_title} removed from your watchlist.`
            : `${movie.movie_title} marked unwatched.`);
    } catch (error) {
        setStatus(error.message, true);
    } finally {
        button.disabled = false;
    }
}

function setAuthMode(mode) {
    authMode = mode;
    const isRegister = mode === "register";
    document.getElementById("auth-heading").textContent = isRegister
        ? "Create your account"
        : "Welcome back";
    document.getElementById("auth-description").textContent = isRegister
        ? "Save your lists and keep your picks close."
        : "Sign in to pick up where you left off.";
    document.getElementById("auth-password").autocomplete = isRegister
        ? "new-password"
        : "current-password";
    document.getElementById("auth-password").minLength = isRegister ? 12 : 1;
    document.getElementById("auth-submit").textContent = isRegister
        ? "Create account"
        : "Sign in";
    document.getElementById("auth-switch-prompt").textContent = isRegister
        ? "Already have an account?"
        : "New to Watch Next?";
    document.getElementById("auth-switch-button").textContent = isRegister
        ? "Sign in"
        : "Create an account";
    authError.textContent = "";
}

function openAuthDialog(mode) {
    setAuthMode(mode);
    authForm.reset();
    authDialog.showModal();
    document.getElementById("auth-email").focus();
}

function updateAccountUI() {
    const isSignedIn = Boolean(currentUser);
    document.getElementById("account-status").textContent = isSignedIn
        ? currentUser.email
        : "Guest mode";
    document.getElementById("sign-in-button").hidden = isSignedIn;
    document.getElementById("register-button").hidden = isSignedIn;
    document.getElementById("sign-out-button").hidden = !isSignedIn;
    document.getElementById("guest-note").hidden = isSignedIn;
}

async function syncGuestLibrary() {
    if (!currentUser || (!guestLibrary.watchlist.length && !guestLibrary.watched.length)) {
        return;
    }
    await request("/library/import", {
        method: "POST",
        body: JSON.stringify(guestLibrary),
    });
    guestLibrary = { watchlist: [], watched: [] };
    saveGuestLibrary();
}

async function submitAuth(event) {
    event.preventDefault();
    const button = document.getElementById("auth-submit");
    const credentials = {
        email: document.getElementById("auth-email").value.trim(),
        password: document.getElementById("auth-password").value,
    };
    button.disabled = true;
    authError.textContent = "";
    try {
        currentUser = await request(authMode === "register" ? "/auth/register" : "/auth/login", {
            method: "POST",
            body: JSON.stringify(credentials),
        });
        updateAccountUI();
        authDialog.close();
        setStatus(`Signed in as ${currentUser.email}.`);
    } catch (error) {
        authError.textContent = error.message;
        return;
    } finally {
        button.disabled = false;
    }

    try {
        await syncGuestLibrary();
    } catch (error) {
        setStatus(
            "You are signed in, but your guest list could not be transferred. It is still saved on this device.",
            true,
        );
        return;
    }

    try {
        await loadLibrary();
    } catch (error) {
        setStatus("You are signed in, but your account library could not be loaded.", true);
    }
}

async function signOut() {
    try {
        await request("/auth/logout", { method: "POST" });
        currentUser = null;
        updateAccountUI();
        await loadLibrary();
        setStatus("You’ve signed out. Your account library is saved.");
    } catch (error) {
        setStatus(error.message, true);
    }
}

async function initialize() {
    try {
        currentUser = await request("/auth/me");
        if (currentUser) {
            try {
                await syncGuestLibrary();
            } catch (error) {
                setStatus("Your saved guest list could not be transferred yet. It remains on this device.", true);
            }
        }
        updateAccountUI();
        await loadLibrary();
    } catch (error) {
        setStatus(error.message, true);
    }
}

searchForm.addEventListener("submit", searchMovies);
document.getElementById("sign-in-button").addEventListener("click", () => {
    openAuthDialog("login");
});
document.getElementById("register-button").addEventListener("click", () => {
    openAuthDialog("register");
});
document.getElementById("sign-out-button").addEventListener("click", signOut);
document.getElementById("auth-switch-button").addEventListener("click", () => {
    setAuthMode(authMode === "login" ? "register" : "login");
});
authForm.addEventListener("submit", submitAuth);
initialize();
