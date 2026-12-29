/** Page /youtube: check a link, choose target, quality and languages, watch the progress. */
import { getElement } from "./dom.js";

interface Language { code: string; original: boolean; }
interface VideoInfo {
    title: string;
    duration: number | null;
    heights: number[];
    languages: Language[];
    videos: string[];
}
interface Season { number: number; next_episode: number; }
interface Series { name: string; seasons: Season[]; }
interface Job {
    name: string;
    status: string;
    step: string;
    percent: number;
    eta: number | null;
    current: number;
    total: number;
    title: string;
    error: string;
    notes: string[];
}

const url = getElement<HTMLInputElement>("url");
const playlist = getElement<HTMLInputElement>("playlist");
const linkForm = getElement<HTMLFormElement>("linkForm");
const downloadForm = getElement<HTMLFormElement>("downloadForm");
const filmName = getElement<HTMLInputElement>("filmName");
const seriesName = getElement<HTMLInputElement>("seriesName");
const season = getElement<HTMLInputElement>("season");
const episode = getElement<HTMLInputElement>("episode");
const quality = getElement<HTMLSelectElement>("quality");
const message = getElement("message");

let chosenSeries: Series | null = null;
/** Link and playlist flag the shown details belong to. */
let checked = { url: "", playlist: false };

function showMessage(text: string): void {
    message.textContent = text;
    message.hidden = text === "";
}

async function api<T>(path: string, body?: unknown): Promise<T> {
    const response = await fetch(`/api/youtube/${path}`, body === undefined ? undefined : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    if (response.status === 401) location.href = "/";
    const data = await response.json().catch(() => ({ error: `Fehler ${response.status}` }));
    if (!response.ok) throw new Error(data.error ?? `Fehler ${response.status}`);
    return data as T;
}

function selectedKind(): string {
    return downloadForm.querySelector<HTMLInputElement>('input[name="kind"]:checked')!.value;
}

function suggestEpisode(): void {
    const found = chosenSeries?.seasons.find((s) => s.number === Number(season.value));
    episode.value = String(found?.next_episode ?? 1);
}

function chooseSeries(series: Series | null, button?: HTMLButtonElement): void {
    chosenSeries = series;
    for (const other of getElement("seriesButtons").querySelectorAll("button")) {
        other.setAttribute("aria-pressed", String(other === button));
    }
    getElement("newSeriesLabel").hidden = series !== null;
    getElement("chosenSeries").textContent = series ? `Gewählt: ${series.name}` : "";
    season.value = String(series?.seasons.at(-1)?.number ?? 1);
    suggestEpisode();
}

async function loadSeries(): Promise<void> {
    const data = await api<{ series: Series[] }>("series");
    const list = getElement("seriesButtons");
    list.replaceChildren(...data.series.map((series) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = series.name;
        button.addEventListener("click", () => chooseSeries(series, button));
        return button;
    }));
}

function showDetails(info: VideoInfo): void {
    getElement("videoTitle").textContent = info.title;
    const minutes = info.duration === null ? "" : `, ${Math.round(info.duration / 60)} Minuten`;
    getElement("videoMeta").textContent = `${info.videos.length} Video(s)${minutes}`
        + (checked.playlist ? ". Qualität und Sprachen vom ersten Video." : "");
    const list = getElement("videoList");
    list.hidden = !checked.playlist;
    list.querySelector("ol")!.replaceChildren(...info.videos.map((title) => {
        const item = document.createElement("li");
        item.textContent = title;
        return item;
    }));
    quality.replaceChildren(...info.heights.map((height) => new Option(`${height}p`, String(height))));

    const names = new Intl.DisplayNames(["de"], { type: "language" });
    const box = getElement("languages");
    if (info.languages.length === 0) {
        box.textContent = "Sprache: nur die Standard-Tonspur verfügbar";
    } else {
        box.replaceChildren("Tonspuren:", ...info.languages.map((language, index) => {
            const label = document.createElement("label");
            const input = document.createElement("input");
            input.type = "checkbox";
            input.value = language.code;
            input.checked = language.original || (index === 0);
            const original = language.original ? " (Original)" : "";
            label.append(input, ` ${names.of(language.code) ?? language.code}${original}`);
            return label;
        }));
    }
    filmName.value = info.title;
    seriesName.value = "";
    downloadForm.hidden = false;
}

linkForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = getElement<HTMLButtonElement>("check");
    button.disabled = true;
    button.textContent = "Liest Daten ...";
    downloadForm.hidden = true;
    showMessage("");
    try {
        checked = { url: url.value, playlist: playlist.checked };
        const info = await api<VideoInfo>("info", checked);
        await loadSeries();
        chooseSeries(null);
        // The name field only appears after "+ Neue Serie anlegen"
        getElement("newSeriesLabel").hidden = true;
        showDetails(info);
    } catch (error) {
        showMessage((error as Error).message);
    } finally {
        button.disabled = false;
        button.textContent = "Weiter";
    }
});

for (const radio of downloadForm.querySelectorAll<HTMLInputElement>('input[name="kind"]')) {
    radio.addEventListener("change", () => {
        getElement("filmFields").hidden = selectedKind() !== "film";
        getElement("seriesFields").hidden = selectedKind() !== "serie";
    });
}
getElement("newSeries").addEventListener("click", () => chooseSeries(null));
season.addEventListener("change", suggestEpisode);

downloadForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const kind = selectedKind();
    const languages = [...getElement("languages").querySelectorAll<HTMLInputElement>("input:checked")]
        .map((input) => input.value);
    const button = getElement<HTMLButtonElement>("start");
    button.disabled = true;
    showMessage("");
    try {
        await api<Job>("download", {
            ...checked,
            kind,
            name: kind === "film" ? filmName.value : chosenSeries?.name ?? seriesName.value,
            season: Number(season.value),
            episode: Number(episode.value),
            height: quality.value === "" ? null : Number(quality.value),
            languages,
        });
        downloadForm.hidden = true;
        url.value = "";
        await refreshJobs();
    } catch (error) {
        showMessage((error as Error).message);
    } finally {
        button.disabled = false;
    }
});

function jobCard(job: Job): HTMLElement {
    const card = document.createElement("div");
    card.className = "job";
    const bar = document.createElement("progress");
    bar.max = 100;
    bar.value = job.percent;
    const count = job.total > 1 ? ` · Video ${job.current} von ${job.total}: ${job.title}` : "";
    const left = job.eta === null ? "" : ` · noch ca. ${Math.ceil(job.eta / 60)} min für diese Spur`;
    const lines = [`${job.name}${count}`, `${job.step} · ${job.percent} %${left}`, job.error, ...job.notes];
    card.append(bar, ...lines.filter((line) => line !== "").map((line) => {
        const paragraph = document.createElement("div");
        paragraph.textContent = line;
        return paragraph;
    }));
    return card;
}

let timer: number | undefined;

/** Shows the own downloads and asks again while one of them is not done. */
async function refreshJobs(): Promise<void> {
    window.clearTimeout(timer);
    try {
        const data = await api<{ jobs: Job[] }>("jobs");
        getElement("jobs").replaceChildren(...data.jobs.reverse().map(jobCard));
        if (data.jobs.some((job) => job.status === "wartet" || job.status === "läuft")) {
            timer = window.setTimeout(refreshJobs, 1500);
        }
    } catch {
        showMessage("Der Download-Dienst ist nicht erreichbar. Ist die Festplatte eingebunden?");
        timer = window.setTimeout(refreshJobs, 5000);
    }
}

refreshJobs();

const cookieFile = getElement<HTMLInputElement>("cookieFile");

function showCookieStatus(savedAt: number | null): void {
    getElement("cookieStatus").textContent = savedAt === null
        ? "Keine Cookies eingerichtet"
        : `Cookies vom ${new Date(savedAt * 1000).toLocaleString("de-DE")}`;
}

/** Only admins get an answer, everybody else keeps the section hidden. */
async function setupCookieUpload(): Promise<void> {
    const response = await fetch("/api/youtube/cookies");
    if (!response.ok) return;
    showCookieStatus(((await response.json()) as { saved_at: number | null }).saved_at);
    getElement("cookieSection").hidden = false;
}

getElement("cookieButton").addEventListener("click", () => cookieFile.click());
cookieFile.addEventListener("change", async () => {
    const file = cookieFile.files?.[0];
    if (!file) return;
    showMessage("");
    try {
        // A cookie file is a few KB, the server refuses requests above 64 KB
        if (file.size > 50_000) throw new Error("Die Datei ist zu groß für eine cookies.txt.");
        const data = await api<{ saved_at: number }>("cookies", { content: await file.text() });
        showCookieStatus(data.saved_at);
        alert("Cookies eingerichtet. Lösche die Datei jetzt von deinem Gerät.");
    } catch (error) {
        showMessage((error as Error).message);
    } finally {
        // So the same file can be chosen again
        cookieFile.value = "";
    }
});

setupCookieUpload();
