import type { PlaceItem } from '@/types/planner.type';
import { calculateDistance } from './distance.util';

export interface RouteOptimizationResult {
  orderedPlaces: PlaceItem[];
  orderedIds: string[];
  beforeKm: number;
  afterKm: number;
  savedKm: number;
  changed: boolean;
}

const hasValidCoords = (p: PlaceItem): boolean =>
  Number.isFinite(p.latitude) && Number.isFinite(p.longitude) && (p.latitude !== 0 || p.longitude !== 0);

const routeTotalKm = (places: PlaceItem[]): number => {
  let km = 0;
  for (let i = 0; i < places.length - 1; i++) {
    if (hasValidCoords(places[i]) && hasValidCoords(places[i + 1])) {
      km += calculateDistance(
        places[i].latitude,
        places[i].longitude,
        places[i + 1].latitude,
        places[i + 1].longitude,
      ).km;
    }
  }
  return Number(km.toFixed(1));
};

/**
 * Tối ưu thứ tự các địa điểm trong 1 ngày bằng Nearest Neighbor + 2-opt,
 * giữ nguyên điểm xuất phát đầu tiên nếu có tọa độ hợp lệ.
 */
export function optimizePlaceOrder(places: PlaceItem[]): RouteOptimizationResult {
  if (places.length <= 2) {
    const km = routeTotalKm(places);
    return {
      orderedPlaces: [...places],
      orderedIds: places.map((p) => p.id),
      beforeKm: km,
      afterKm: km,
      savedKm: 0,
      changed: false,
    };
  }

  const withCoords = places.filter(hasValidCoords);
  const withoutCoords = places.filter((p) => !hasValidCoords(p));
  const beforeKm = routeTotalKm(places);

  if (withCoords.length <= 2) {
    return {
      orderedPlaces: [...places],
      orderedIds: places.map((p) => p.id),
      beforeKm,
      afterKm: beforeKm,
      savedKm: 0,
      changed: false,
    };
  }

  // 1. Nearest Neighbor starting from first place with coordinates
  const ordered: PlaceItem[] = [withCoords[0]];
  const remaining = withCoords.slice(1);

  while (remaining.length > 0) {
    const last = ordered[ordered.length - 1];
    let bestIdx = 0;
    let bestKm = Infinity;
    for (let i = 0; i < remaining.length; i++) {
      const dist = calculateDistance(
        last.latitude,
        last.longitude,
        remaining[i].latitude,
        remaining[i].longitude,
      ).km;
      if (dist < bestKm) {
        bestKm = dist;
        bestIdx = i;
      }
    }
    ordered.push(remaining.splice(bestIdx, 1)[0]);
  }

  // 2. 2-opt pass (preserving starting node at index 0)
  let improved = true;
  while (improved) {
    improved = false;
    for (let i = 1; i < ordered.length - 1; i++) {
      for (let j = i + 1; j < ordered.length; j++) {
        const candidate = [
          ...ordered.slice(0, i),
          ...ordered.slice(i, j + 1).reverse(),
          ...ordered.slice(j + 1),
        ];
        if (routeTotalKm(candidate) < routeTotalKm(ordered)) {
          ordered.splice(0, ordered.length, ...candidate);
          improved = true;
        }
      }
    }
  }

  const finalOrdered = [...ordered, ...withoutCoords];
  const afterKm = routeTotalKm(finalOrdered);

  // Only adopt if strictly shorter than original route
  if (afterKm >= beforeKm) {
    return {
      orderedPlaces: [...places],
      orderedIds: places.map((p) => p.id),
      beforeKm,
      afterKm: beforeKm,
      savedKm: 0,
      changed: false,
    };
  }

  const changed = finalOrdered.some((p, idx) => p.id !== places[idx].id);
  return {
    orderedPlaces: finalOrdered,
    orderedIds: finalOrdered.map((p) => p.id),
    beforeKm,
    afterKm,
    savedKm: Number((beforeKm - afterKm).toFixed(1)),
    changed,
  };
}
