export const imageInputTypes = 'image/jpeg,image/png,image/webp';
export const imageInputHint = 'JPG, PNG hoặc WebP · Tối đa 5 MB';

export function isSupportedImage(file: File) {
  return imageInputTypes.split(',').includes(file.type) && file.size <= 5 * 1024 * 1024;
}
