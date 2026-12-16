<template>
  <span class="trip-logo">Trip<span>Planner</span></span>
</template>

<style scoped>
.trip-logo {
  display: inline-block;
  white-space: nowrap;
  font-family: 'Be Vietnam Pro', sans-serif;
  font-size: clamp(1.25rem, 2.8vw, 1.5rem);
  font-weight: 900;
  line-height: 1.25;
  letter-spacing: -0.035em;
  color: #0f172a;
}
.trip-logo > span { color: #0284c7; }
.trip-logo.small { font-size: 1rem; }
:global(html.dark) .trip-logo { color: #f8fafc; }
:global(html.dark) .trip-logo > span { color: #7dd3fc; }
</style>
