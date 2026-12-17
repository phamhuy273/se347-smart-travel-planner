import photos from './destinationPhotos.json';
import fallback from '@/assets/landing-bg.png';
import dalat from '@/assets/my_planner/DaLat.png';
import ninhbinh from '@/assets/my_planner/NinhBinh.png';
import sapa from '@/assets/my_planner/Sapa.png';
import bali from '@/assets/trips/bali.jpg';

// Lead photographs of the corresponding destination pages on vietnam.travel.
const covers = new Map(Object.entries({ ...photos, bali }));
const aliases = new Map(Object.entries({
  'sai gon': 'ho chi minh city', saigon: 'ho chi minh city', hcm: 'ho chi minh city', hanoi: 'ha noi',
  hcmc: 'ho chi minh city', tphcm: 'ho chi minh city', 'ho chi minh': 'ho chi minh city',
  dalat: 'da lat', danang: 'da nang', 'sa pa': 'sapa', 'vinh ha long': 'ha long',
  'halong bay': 'ha long', 'nha trang city': 'nha trang',
}));

export function destinationKey(destination = '') {
  const key = destination.split(/[,;|]/)[0].normalize('NFD').toLowerCase()
    .replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/[^a-z0-9]+/g, ' ')
    .trim().replace(/^(thanh pho|tp|tinh|thi xa) /, '').replace(/ (viet nam|vietnam)$/, '');
  const resolved = aliases.get(key) ?? key;
  return resolved.endsWith(' city') && !covers.has(resolved) ? resolved.slice(0, -5) : resolved;
}

export function destinationPhoto(destination = '') {
  return covers.get(destinationKey(destination));
}

export function tripCover(destination?: string | null, custom?: string | null) {
  if (custom && /^(https?:|blob:|\/|data:image\/)/i.test(custom)) return custom;
  return destinationPhoto(destination || '') || fallback;
}

const backups = new Map([[photos['da lat'], dalat], [photos['ninh binh'], ninhbinh], [photos.sapa, sapa]]);
export function coverError(event: Event) {
  const img = event.target as HTMLImageElement;
  if (img.getAttribute('src') !== fallback) img.src = backups.get(img.src) || fallback;
}
