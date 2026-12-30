import { shallowRef, watch } from 'vue';

export function useDebounce(source, delay = 150) {
  const result = shallowRef(source.value);
  watch(
    source,
    (value, _, cleanup) => {
      if (value === '') {
        result.value = value;
        return;
      }
      const timer = setTimeout(() => {
        result.value = value;
      }, delay);
      cleanup(() => clearTimeout(timer));
    },
    { flush: 'sync' },
  );
  return result;
}
