import type { NavigationSlice, SliceCreator } from './types';

export const createNavigationSlice: SliceCreator<NavigationSlice> = (set, get) => ({
  images: [],
  currentImageId: null,
  currentImageIndex: -1,
  showDialogueBeforeNextImage: false,

  setImages: (images) => {
    const { currentImageId } = get();
    set({ images, currentImageIndex: images.findIndex(img => img.image_id === currentImageId) });
  },

  setCurrentImage: (imageId) => {
    if (typeof imageId !== 'string' || imageId.trim() === '') {
      console.error('[IRIS] setCurrentImage: Invalid image ID', imageId);
      return;
    }
    set({ currentImageId: imageId, currentImageIndex: get().images.findIndex(img => img.image_id === imageId) });
  },

  getPrevImageId: () => {
    const { images, currentImageIndex, series } = get();
    if (currentImageIndex < 0 || images.length < 2) return null;
    if (series) {
      // A time series: the first date of the location before this one
      const location = images[currentImageIndex].location;
      const locations = images.map((i) => i.location).filter((l, k, all) => all.indexOf(l) === k);
      if (locations.length < 2) return null;
      const previous = locations[(locations.indexOf(location) - 1 + locations.length) % locations.length];
      return images.find((i) => i.location === previous)?.image_id ?? null;
    }
    return images[(currentImageIndex - 1 + images.length) % images.length].image_id;
  },

  setShowDialogueBeforeNextImage: (show) => set({ showDialogueBeforeNextImage: show }),
});
