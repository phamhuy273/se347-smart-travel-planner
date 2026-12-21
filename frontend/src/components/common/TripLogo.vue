<template>
  <span class="trip-logo">
    <img src="/tripplanner.webp" alt="" width="36" height="36" />
    <span>Trip<span>Planner</span></span>
  </span>
</template>

<style scoped>
.trip-logo {
  display: inline-flex;
  align-items: center;
  gap: 0.32em;
  vertical-align: middle;
  white-space: nowrap;
  font-family: 'Be Vietnam Pro', sans-serif;
  font-size: clamp(1.25rem, 2.8vw, 1.5rem);
  font-weight: 900;
  line-height: 1.25;
  letter-spacing: -0.035em;
  color: #0f172a;
}
.trip-logo > span > span { color: #0284c7; }
.trip-logo img {
  /* The supplied square artwork has a 1/8 white margin on each side. */
  width: 1.5em;
  height: 1.5em;
  flex: none;
  transform: scale(1.33333);
  clip-path: inset(12.6% round 16%);
}
@media (max-width: 400px) {
  .trip-logo { font-size: 1rem; }
}
.trip-logo.small { font-size: 1rem; }
:global(html.dark .trip-logo) { color: #f8fafc; }
:global(html.dark .trip-logo > span > span) { color: #7dd3fc; }
</style>
