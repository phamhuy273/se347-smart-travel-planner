import photos from './landmarkPhotos.json';
import { destinationKey } from './tripCover';
import { straightLineKm } from '@/utils/distance.util';

// Only use images reviewed against the attraction, never a generic city cover.
function normalize(name: string) {
  return name.normalize('NFD').toLowerCase().replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd').replace(/[^a-z0-9]+/g, ' ').trim();
}

export function localHighlights(destination: string) {
  const city = destinationKey(destination);
  return photos.filter(item => destinationKey(item.city) === city);
}

export function tourismPhoto(name: string, lat: number, lng: number) {
  const key = normalize(name);
  return photos.find(item => item.names.some(alias => normalize(alias) === key)
    && straightLineKm(lat, lng, item.lat, item.lng) <= 0.65);
}

export function tourismCredit(url: string) {
  return photos.find(item => item.url === url)?.source;
}
