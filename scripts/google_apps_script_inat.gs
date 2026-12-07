/**
 * Google Apps Script: Ontario iNaturalist Relay -> Cloudflare Worker
 *
 * Fetches photo-backed Ontario (place_id=6883) iNaturalist observations across
 * Birds, Mammals, Amphibians, Insects, and Threatened taxa from Google's clean IPs
 * and forwards them to POST /api/ingest-inat on your Cloudflare Worker.
 *
 * Setup:
 * 1. Open https://script.google.com -> New project -> paste this file.
 * 2. Project Settings -> Script Properties -> add INGEST_SECRET = <your secret>.
 * 3. Run syncInaturalistToDesk() once to authorize external requests.
 * 4. Triggers -> Add Trigger -> syncInaturalistToDesk -> Time-driven -> Minutes timer -> Every 30 minutes.
 */

const WORKER_INGEST_URL = "https://wildlife-twitch.mikesvendsen.net/api/ingest-inat";
const INAT_BASE_URL = "https://api.inaturalist.org/v1/observations";
const PLACE_ID = 6883;
const PER_PAGE = 60;
const BACK_DAYS = 3;

function syncInaturalistToDesk() {
  const secret = PropertiesService.getScriptProperties().getProperty("INGEST_SECRET");
  if (!secret) {
    throw new Error("Missing Script Property: INGEST_SECRET");
  }

  const since = new Date(Date.now() - BACK_DAYS * 86400 * 1000);
  const d1 = Utilities.formatDate(since, "America/Toronto", "yyyy-MM-dd");

  const common =
    INAT_BASE_URL +
    "?place_id=" + PLACE_ID +
    "&photos=true&verifiable=true&mappable=true&captive=false" +
    "&rank=species,subspecies,hybrid,complex" +
    "&d1=" + d1 +
    "&per_page=" + PER_PAGE +
    "&order=desc&order_by=created_at";

  const urls = [
    common + "&iconic_taxa=Aves",
    common + "&iconic_taxa=Mammalia",
    common + "&iconic_taxa=Amphibia",
    common + "&iconic_taxa=Insecta",
    common + "&iconic_taxa=Aves,Mammalia,Amphibia,Insecta&threatened=true",
  ];

  const seenIds = {};
  const compactResults = [];

  for (let i = 0; i < urls.length; i++) {
    if (i > 0) Utilities.sleep(500);
    const resp = UrlFetchApp.fetch(urls[i], {
      muteHttpExceptions: true,
      headers: {
        "Accept": "application/json",
        "User-Agent": "OntarioWildlifeTwitchDesk-Relay/1.0",
      },
    });
    if (resp.getResponseCode() !== 200) {
      Logger.log("iNat fetch status " + resp.getResponseCode() + " for " + urls[i]);
      continue;
    }

    const data = JSON.parse(resp.getContentText());
    const results = Array.isArray(data.results) ? data.results : [];
    for (const item of results) {
      if (!item || typeof item.id !== "number" || seenIds[item.id]) continue;
      seenIds[item.id] = true;
      compactResults.push(trimObservation_(item));
    }
  }

  if (compactResults.length === 0) {
    Logger.log("No iNaturalist observations fetched; skipping Worker POST.");
    return;
  }

  const pushResp = UrlFetchApp.fetch(WORKER_INGEST_URL, {
    method: "post",
    contentType: "application/json",
    muteHttpExceptions: true,
    headers: {
      "Authorization": "Bearer " + secret,
    },
    payload: JSON.stringify({ observations: compactResults }),
  });

  Logger.log("Worker response (" + pushResp.getResponseCode() + "): " + pushResp.getContentText());
  if (pushResp.getResponseCode() < 200 || pushResp.getResponseCode() >= 300) {
    throw new Error("Worker ingest failed: HTTP " + pushResp.getResponseCode());
  }
}

function trimObservation_(item) {
  const taxon = item.taxon
    ? {
        id: item.taxon.id,
        name: item.taxon.name,
        preferred_common_name: item.taxon.preferred_common_name,
        iconic_taxon_name: item.taxon.iconic_taxon_name,
        rank_level: item.taxon.rank_level,
        threatened: item.taxon.threatened,
        observations_count: item.taxon.observations_count,
      }
    : null;
  const photos = Array.isArray(item.photos)
    ? item.photos.slice(0, 1).map((p) => ({
        url: p.url,
        attribution: p.attribution,
        license_code: p.license_code,
        hidden: p.hidden,
      }))
    : [];
  const user = item.user ? { login: item.user.login } : null;

  return {
    id: item.id,
    species_guess: item.species_guess,
    observed_on: item.observed_on,
    time_observed_at: item.time_observed_at,
    place_guess: item.place_guess,
    geojson: item.geojson,
    location: item.location,
    captive: item.captive,
    mappable: item.mappable,
    obscured: item.obscured,
    geoprivacy: item.geoprivacy,
    taxon_geoprivacy: item.taxon_geoprivacy,
    quality_grade: item.quality_grade,
    uri: item.uri,
    user: user,
    taxon: taxon,
    photos: photos,
  };
}
