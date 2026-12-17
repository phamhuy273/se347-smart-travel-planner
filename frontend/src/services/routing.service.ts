import { ref } from 'vue';
import axios from 'axios';

const GOONG_API_KEY = import.meta.env.VITE_GOONG_API_KEY || '';
const hasValidGoongKey = () =>
  Boolean(GOONG_API_KEY && GOONG_API_KEY.trim().length > 5 && !GOONG_API_KEY.includes('your_'));

export interface LatLngPoint {
  lat: number;
  lng: number;
}

export interface DrivingSegment {
  coordinates: [number, number][]; // GeoJSON [lng, lat][] along driving roads
  midpoint: [number, number]; // [lng, lat] on road polyline
  distanceMeters: number;
  durationSeconds: number;
  km: number;
  distanceText: string;
  durationText: string;
  source: 'goong' | 'osrm' | 'fallback';
}

// Reactive version counter to update Vue computed properties when new routes finish fetching
export const drivingRouteVersion = ref(0);

const segmentCache = new Map<string, DrivingSegment>();
const inFlightRequests = new Map<string, Promise<DrivingSegment | null>>();
const failedCooldown = new Map<string, number>();

export function buildSegmentKey(from: LatLngPoint, to: LatLngPoint): string {
  return `${from.lat.toFixed(5)},${from.lng.toFixed(5)}->${to.lat.toFixed(5)},${to.lng.toFixed(5)}`;
}

export function formatDistanceMeters(meters: number): string {
  if (!Number.isFinite(meters) || meters <= 0) return '0 m';
  if (meters < 1000) return `${Math.round(meters)} m`;
  return `${(meters / 1000).toFixed(1)} km`;
}

export function formatDurationSeconds(seconds: number): string {
  const totalMinutes = Math.max(1, Math.round(seconds / 60));
  if (totalMinutes < 60) return `${totalMinutes} phút`;
  const hours = Math.floor(totalMinutes / 60);
  const mins = totalMinutes % 60;
  return mins > 0 ? `${hours}g ${mins}p` : `${hours} giờ`;
}

/**
 * Decode Google/Goong Encoded Polyline (lat, lng * 1e5) -> GeoJSON [lng, lat][]
 */
export function decodeEncodedPolyline(encoded: string): [number, number][] {
  const coords: [number, number][] = [];
  let index = 0;
  let lat = 0;
  let lng = 0;

  while (index < encoded.length) {
    let shift = 0;
    let result = 0;
    let byte = 0;
    do {
      byte = encoded.charCodeAt(index++) - 63;
      result |= (byte & 0x1f) << shift;
      shift += 5;
    } while (byte >= 0x20 && index < encoded.length);
    lat += result & 1 ? ~(result >> 1) : result >> 1;

    shift = 0;
    result = 0;
    do {
      byte = encoded.charCodeAt(index++) - 63;
      result |= (byte & 0x1f) << shift;
      shift += 5;
    } while (byte >= 0x20 && index < encoded.length);
    lng += result & 1 ? ~(result >> 1) : result >> 1;

    coords.push([lng / 1e5, lat / 1e5]);
  }

  return coords;
}

/**
 * Pick a point located along the actual road polyline near the halfway path length.
 */
export function getPolylineMidpoint(coords: [number, number][]): [number, number] {
  if (coords.length === 0) return [0, 0];
  if (coords.length <= 2) {
    return [
      (coords[0][0] + coords[coords.length - 1][0]) / 2,
      (coords[0][1] + coords[coords.length - 1][1]) / 2,
    ];
  }

  let totalLength = 0;
  const segLengths: number[] = [];
  for (let i = 0; i < coords.length - 1; i++) {
    const dx = coords[i + 1][0] - coords[i][0];
    const dy = coords[i + 1][1] - coords[i][1];
    const len = Math.hypot(dx, dy);
    segLengths.push(len);
    totalLength += len;
  }

  const half = totalLength / 2;
  let acc = 0;
  for (let i = 0; i < segLengths.length; i++) {
    const segLen = segLengths[i];
    if (acc + segLen >= half && segLen > 0) {
      const t = (half - acc) / segLen;
      return [
        coords[i][0] + (coords[i + 1][0] - coords[i][0]) * t,
        coords[i][1] + (coords[i + 1][1] - coords[i][1]) * t,
      ];
    }
    acc += segLen;
  }

  return coords[Math.floor(coords.length / 2)];
}

export function getCachedDrivingSegment(
  from: LatLngPoint,
  to: LatLngPoint
): DrivingSegment | null {
  if (![from,to].every(validPoint)) return null;
  return segmentCache.get(buildSegmentKey(from, to)) ?? null;
}

async function fetchFromGoong(from: LatLngPoint, to: LatLngPoint): Promise<DrivingSegment | null> {
  if (!hasValidGoongKey()) return null;
  try {
    const res = await axios.get('https://rsapi.goong.io/Direction', {
      params: {
        origin: `${from.lat},${from.lng}`,
        destination: `${to.lat},${to.lng}`,
        vehicle: 'car',
        api_key: GOONG_API_KEY,
      },
      timeout: 5500,
    });
    const route = res.data?.routes?.[0];
    const leg = route?.legs?.[0];
    const points: string | undefined = route?.overview_polyline?.points;
    if (!points) return null;

    const coords = decodeEncodedPolyline(points);
    if (coords.length < 2) return null;

    const distanceMeters = Number(leg?.distance?.value ?? 0);
    const durationSeconds = Number(leg?.duration?.value ?? 0);

    return {
      coordinates: coords,
      midpoint: getPolylineMidpoint(coords),
      distanceMeters,
      durationSeconds,
      km: Number((distanceMeters / 1000).toFixed(1)),
      distanceText: formatDistanceMeters(distanceMeters),
      durationText: formatDurationSeconds(durationSeconds),
      source: 'goong',
    };
  } catch {
    return null;
  }
}

// Space out requests to the public routing server across all days.
let nextSlot = 0;
async function fetchFromOsrm(from: LatLngPoint, to: LatLngPoint): Promise<DrivingSegment | null> {
  try {
    const now = Date.now();
    const delay = Math.max(0, nextSlot - now);
    nextSlot = now + delay + 1050;
    if (delay) await new Promise(resolve => setTimeout(resolve, delay));
    const url = `https://router.project-osrm.org/route/v1/driving/${from.lng},${from.lat};${to.lng},${to.lat}`;
    const res = await axios.get(url, {
      params: {
        overview: 'full',
        geometries: 'geojson',
      },
      timeout: 6500,
    });

    if (res.data?.waypoints?.some((w: {distance:number}) => w.distance > 500)) return null;
    if (res.data?.code !== 'Ok') return null;
    const route = res.data?.routes?.[0];
    const rawCoords = route?.geometry?.coordinates;
    if (!Array.isArray(rawCoords) || rawCoords.length < 2) return null;

    const coords: [number, number][] = rawCoords.map((c: [number, number]) => [
      Number(c[0]),
      Number(c[1]),
    ]);
    const distanceMeters = Number(route.distance ?? 0);
    const durationSeconds = Number(route.duration ?? 0);

    return {
      coordinates: coords,
      midpoint: getPolylineMidpoint(coords),
      distanceMeters,
      durationSeconds,
      km: Number((distanceMeters / 1000).toFixed(1)),
      distanceText: formatDistanceMeters(distanceMeters),
      durationText: formatDurationSeconds(durationSeconds),
      source: 'osrm',
    };
  } catch {
    return null;
  }
}

/**
 * Fetch and cache real car driving route geometry, distance, and duration between two stops.
 * Prefers Goong Direction (vehicle=car) and falls back to OSRM driving network.
 */
export async function fetchDrivingSegment(
  from: LatLngPoint,
  to: LatLngPoint
): Promise<DrivingSegment | null> {
  if (![from,to].every(validPoint)) return null;

  const key = buildSegmentKey(from, to);
  const cached = segmentCache.get(key);
  if (cached) return cached;

  // Identical coordinates -> zero-length road segment
  if (Math.abs(from.lat - to.lat) < 1e-5 && Math.abs(from.lng - to.lng) < 1e-5) {
    const trivial: DrivingSegment = {
      coordinates: [
        [from.lng, from.lat],
        [to.lng, to.lat],
      ],
      midpoint: [from.lng, from.lat],
      distanceMeters: 0,
      durationSeconds: 0,
      km: 0,
      distanceText: '0 m',
      durationText: '0 phút',
      source: 'fallback',
    };
    segmentCache.set(key, trivial);
    drivingRouteVersion.value++;
    return trivial;
  }

  const lastFail = failedCooldown.get(key);
  if (lastFail && Date.now() - lastFail < 60_000) {
    return null;
  }

  const existingPromise = inFlightRequests.get(key);
  if (existingPromise) return existingPromise;

  const requestPromise = (async () => {
    try {
      const result = (await fetchFromGoong(from, to)) ?? (await fetchFromOsrm(from, to));
      if (result && Number.isFinite(result.distanceMeters) && result.distanceMeters > 0
          && Number.isFinite(result.durationSeconds) && result.durationSeconds > 0
          && result.coordinates.every(([lng,lat]) => validPoint({lng,lat}))) {
        segmentCache.set(key, result);
        drivingRouteVersion.value++;
        return result;
      }
      failedCooldown.set(key, Date.now());
      drivingRouteVersion.value++;
      return null;
    } finally {
      inFlightRequests.delete(key);
    }
  })();

  inFlightRequests.set(key, requestPromise);
  return requestPromise;
}

type Stop = { latitude:number; longitude:number; dayNumber?:number };
const point = (p:Stop) => ({lat:p.latitude, lng:p.longitude});
function validPoint(p:LatLngPoint) {
  return Number.isFinite(p.lat) && Number.isFinite(p.lng) && Math.abs(p.lat)<=90 &&
    Math.abs(p.lng)<=180 && !(p.lat===0 && p.lng===0);
}

export function loadLeg(a:Stop,b:Stop) {
  return fetchDrivingSegment(point(a),point(b));
}

export function roadLeg(a:Stop,b:Stop) {
  void drivingRouteVersion.value;
  return getCachedDrivingSegment(point(a),point(b));
}

export function legStatus(a:Stop,b:Stop) {
  void drivingRouteVersion.value;
  const from=point(a), to=point(b);
  if (!validPoint(from) || !validPoint(to)) return 'Thiếu tọa độ';
  return failedCooldown.has(buildSegmentKey(from,to)) ? 'Chưa có tuyến ô tô' : 'Đang tìm đường…';
}

export function roadSummary(stops:Stop[], withTime=false) {
  let meters=0, seconds=0, count=0;
  for (let i=1;i<stops.length;i++) {
    const a=stops[i-1], b=stops[i];
    if (a.dayNumber !== b.dayNumber) continue;
    const leg=roadLeg(a,b);
    if (!leg) return null;
    meters+=leg.distanceMeters;
    seconds+=leg.durationSeconds;
    count++;
  }
  if (!count) return null;
  return formatDistanceMeters(meters)+(withTime && seconds ? ' · ~'+formatDurationSeconds(seconds) : '');
}
